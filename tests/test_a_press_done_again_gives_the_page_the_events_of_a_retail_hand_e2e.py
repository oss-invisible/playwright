"""A press done again on a button the page drew again gives the page the events retail Firefox 162 gives a person's hand (F399).

A page can draw its button again while it is pressed. When it does so on its own, the person sees that nothing happened and presses the new button; when it
does so from the ``mousedown`` of the button, the change is what the press did and the person presses once. The page is the same on both sides and keeps
its own record of what it was given: the type, the order, the target and the ``detail`` of every ``pointerdown``, ``mousedown``, ``pointerup``,
``mouseup``, ``click`` and ``dblclick``, and the moment it drew the button again among them. That record of ours has to be the record of retail Firefox
162 (the reference of ``tests/_retail_reference.py``: the official build, driven by Marionette alone) pressed by the hand.

THE HAND holds the button down and waits between two presses for as long as ours did, read from the record of ours, so that both browsers are asked the
same thing at the same pace: ``detail`` and ``dblclick`` follow the time between two presses. How many times it presses is what the person does, and not
what ours did. Ours goes first, retail second, one browser at a time.

One wait is longer on retail. A person's Firefox on Windows counts a second click when the second press comes within the double-click time of the system
of the first press (``widget/windows/nsWindow.cpp:4405``, ``GetDoubleClickTime``, 500 ms unless the person changes it). The reference hand has its own
count: Marionette counts it when the press comes within ``CLICK_INTERVAL``, 640 ms, of the release (``remote/shared/webdriver/Actions.sys.mjs:44``). When
ours waited longer than the system's time, a person's second press there is a first click, so the reference hand waits longer than Marionette's interval
and counts it the same way.

The hold is a person's (``HOLD_MS``). A press held for no time is done before the page draws, so it is not judged: what ours does then is printed.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler

import pytest
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _waits import wait_until

# The hand's mouse and the focus of the reference: one desktop, so this file has it to itself.
pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: How long the button is held down, in milliseconds: tens of them, as a person's click, and several frames of the page.
HOLD_MS = 90
#: What the hand waits between two presses when ours pressed once and so left no pause to read: the records differ then in any case.
PAUSE_OF_A_PERSON_MS = 1000
#: The double-click time of Windows as the system ships (``nsWindow.cpp:4405``).
DOUBLE_CLICK_TIME_MS = 500
#: A wait the reference hand's own count takes as two first clicks: beyond its ``CLICK_INTERVAL`` of 640 ms (``Actions.sys.mjs:44``).
PAUSE_BEYOND_THE_REFERENCE_COUNT_MS = 700
#: The middle of the button, in the viewport.
AT = (200, 130)

HEAD = """<!doctype html><meta charset="utf-8"><title>press</title>
<style>button { position: fixed; left: 100px; top: 100px; width: 200px; height: 60px; }</style>
<body><script>
window.log = [];
["pointerdown", "mousedown", "pointerup", "mouseup", "click", "dblclick"].forEach(function (type) {
  window.addEventListener(type, function (event) {
    const node = event.target;
    window.log.push([type, node.dataset && node.dataset.n ? node.id + node.dataset.n : node.localName, event.detail, event.timeStamp]);
  }, true);
});
let drawn = 0;
function button() {
  const node = document.createElement("button");
  node.id = node.textContent = "go";
  node.dataset.n = ++drawn;
  document.body.appendChild(node);
  return node;
}
function drawAgain(old) {
  old.remove();
  button();
  window.log.push(["redrawn", "", 0, performance.now()]);
}
"""

#: The page draws its button again on its own while it is held: in a task of its own after the first press, never after a time, and not from the
#: mousedown. Not after frames: neither browser promises that two of them are drawn within a hold.
ON_ITS_OWN = """
const first = button();
window.addEventListener("pointerdown", function () {
  setTimeout(function () { drawAgain(first); }, 0);
}, {capture: true, once: true});
"""

#: The page draws its button again in the handler of the mousedown of that button.
FROM_THE_MOUSEDOWN = """
const first = button();
first.addEventListener("mousedown", function () { drawAgain(first); });
"""

PAGES = {"/on-its-own": ON_ITS_OWN, "/from-the-mousedown": FROM_THE_MOUSEDOWN}


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        script = PAGES.get(self.path)
        body = (HEAD + script + "</script></body>").encode() if script else b""
        self.send_response(200 if script else 404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base():
    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _ours(firefox_binary, url, hold_ms, humanize):
    """What the click raised (None when it was done) and what the page saw of it."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=humanize) as browser:
        context = browser.new_context()
        try:
            page = context.new_page()
            page.goto(url)
            raised = None
            try:
                page.click("#go", delay=hold_ms)
            except Exception as exc:  # the class is the client's own; the message is read by the caller
                raised = str(exc)
            return raised, page.evaluate("() => window.log")
        finally:
            context.close()


def _retail(url, presses, hold_ms, pause_ms):
    """What the page sees of retail Firefox when the hand presses the middle of the button ``presses`` times."""
    steps = [{"type": "pointerMove", "duration": 0, "x": AT[0], "y": AT[1], "origin": "viewport"}]
    for number in range(presses):
        if number:
            steps.append({"type": "pause", "duration": pause_ms})
        steps += [{"type": "pointerDown", "button": 0}, {"type": "pause", "duration": hold_ms}, {"type": "pointerUp", "button": 0}]
    hand = {"type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"}, "actions": steps}

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        session.call("content", "WebDriver:PerformActions", {"actions": [hand]})
        session.call("content", "WebDriver:ReleaseActions", {})
        released = "(window.wrappedJSObject || window).log.filter(function (entry) { return entry[0] === 'pointerup'; }).length"
        wait_until(lambda: driver.eval(released) >= presses, 20.0, lambda: driver.wait_for_timeout(100))
        return driver.eval("(window.wrappedJSObject || window).log")


def _given(log):
    """What is compared: everything of the record but the clock."""
    return [tuple(entry[:3]) for entry in log]


def _rhythm(log):
    """How long each press was held, and how long passed between a release and the next press, in milliseconds."""
    downs = [entry[3] for entry in log if entry[0] == "pointerdown"]
    ups = [entry[3] for entry in log if entry[0] == "pointerup"]
    return [round(up - down) for down, up in zip(downs, ups)], [round(down - up) for up, down in zip(ups, downs[1:])]


def _drawn_again_while_held(log):
    kinds = [entry[0] for entry in log]
    return "redrawn" in kinds and "pointerup" in kinds and kinds.index("redrawn") < kinds.index("pointerup")


@pytest.mark.parametrize("humanize", [True, False], ids=["humanized", "not-humanized"])
@pytest.mark.parametrize("path, presses", [("/on-its-own", 2), ("/from-the-mousedown", 1)], ids=["on-its-own", "from-the-mousedown"])
def test_a_button_drawn_again_gives_the_page_the_events_of_a_retail_hand(firefox_binary, base, capsys, path, presses, humanize):
    raised, ours = _ours(firefox_binary, base + path, HOLD_MS, humanize)
    assert raised is None, "ours raised %r; the page saw %r" % (raised, ours)
    assert _drawn_again_while_held(ours), "broken control: on ours the button was not drawn again while it was held: %r" % (ours,)
    holds, pauses = _rhythm(ours)
    pause = pauses[0] if pauses else PAUSE_OF_A_PERSON_MS
    if pause > DOUBLE_CLICK_TIME_MS:
        pause = max(pause, PAUSE_BEYOND_THE_REFERENCE_COUNT_MS)
    retail = _retail(base + path, presses, holds[0], pause)
    assert _drawn_again_while_held(retail), "broken control: on retail the button was not drawn again while it was held: %r" % (retail,)
    with capsys.disabled():
        print("\n[measure] %s: held and paused for %r ms on ours, %r ms on retail" % (path, (holds, pauses), _rhythm(retail)))
    assert _given(ours) == _given(retail), "the page was given other events than retail's hand gives it\nours   %r\nretail %r" % (ours, retail)


def test_what_a_press_held_for_no_time_does_is_printed(firefox_binary, base, capsys):
    raised, log = _ours(firefox_binary, base + "/on-its-own", 0, False)
    with capsys.disabled():
        print("\n[measure] a press held for no time on a button drawn again on its own: raised %r, held and paused for %r ms, the page saw %r (not a verdict)"
              % (raised, _rhythm(log), _given(log)))

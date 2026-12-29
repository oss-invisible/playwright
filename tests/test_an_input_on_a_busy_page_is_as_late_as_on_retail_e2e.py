"""An input on a busy page is as late as on retail.

A page reads this: it works now and then, and every handler notes ``performance.now() - event.timeStamp``. The stamp is the birth of the event. A user's input is born when the hand acts,
whatever the page is doing, so an input that meets the page at work waits for the work to end and reads that wait. An input born only after the page has answered a question of the
client reads no wait at all, and a page that keeps count sees a hand that never presses while it works.

THE PAGE works W ms every P ms and posts a message to itself at the start of each piece of work. THE TIME of every input is chosen without looking at the page: a wait of the work, a margin and up to one whole period.
Ours is the product as shipped (humanized): ``mouse.wheel``, ``mouse.down`` and ``locator.click`` on targets spread over the page. Retail is Mozilla's Firefox with the
events sent from chrome through the widget (``tests/_retail_reference.py``), one browser at a time.

WHAT IS JUDGED, of each action and each page: the share of inputs that waited, that waited more than half of the work and more than four fifths of it, and, of the ones that waited, the share whose
handler ran after the message the page had posted before the input arrived. Each share of ours is compared with retail's by Fisher's exact test (``wpt_bank/judge.py``). A real input is already
some milliseconds old when the page hears it and one sent from chrome is not, so an input has waited only when it is older than that age can be (``AGE_MS``).

The second half is of a free page: the events of each gesture of a hand, in order, are those the client gave before the input was born at once, and a click that the page moves or
covers under the hand still ends on the button.
"""
from __future__ import annotations

import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from _retail_reference import RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _waits import wait_until
from invisible_playwright import InvisiblePlaywright

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wpt_bank"))
import judge  # noqa: E402

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: name -> (work ms, period ms): both pages work half of the time, one in short pieces and one in long ones.
PAGES = {"50-of-100": (50, 100), "200-of-400": (200, 400)}
ACTIONS = ("wheel", "mouse_down", "locator_click")
#: Ten runs of this file must fit in one job (changed-browser.yml). Forty inputs tell a hand that never waits from retail's on both pages.
ROUNDS = 40
#: The most a real input is old when the page hears it and is not waiting: retail Windows with real input, 15 to 18 ms at the 90th percentile (``invisible_core.juggler._behaviour.InputLatency``).
AGE_MS = 20
SEED = 42
PIN = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
#: The PC of the free page declares a touch screen, which tap needs; the events of the mouse are the same on it.
FREE_PIN = dict(PIN, **{"hardware.max_touch_points": 5})
#: Where the hand stands before a gesture whose every event is compared: its way from there to #b passes over no other element.
START = (300, 30)
#: Where the targets of the locator clicks stand: far enough apart for the hand's paths to differ in length.
SPOTS = ((40, 40), (520, 60), (980, 40), (60, 300), (900, 320), (40, 560), (500, 540), (960, 520))

BUSY = """<!doctype html><meta charset=utf-8><title>busy</title>
<style>body{margin:0;height:50000px}button{position:fixed;width:120px;height:50px}</style>
%s
<script>
const q = new URLSearchParams(location.search), W = +q.get('w'), P = +q.get('p');
window.got = [];
const channel = new MessageChannel();
let posted = 0, ran = 0;
channel.port1.onmessage = e => { ran = e.data; };
for (const type of ['wheel', 'mousedown'])
  addEventListener(type, e => got.push([type, performance.now() - e.timeStamp, ran >= posted]), {passive: true, capture: true});
setInterval(() => {
  channel.port2.postMessage(++posted);
  const end = performance.now() + W;
  while (performance.now() < end);
}, P);
</script>""" % "".join('<button id=b%d style="left:%dpx;top:%dpx">%d</button>' % (i, x, y, i) for i, (x, y) in enumerate(SPOTS))

FREE = """<!doctype html><meta charset=utf-8><title>free</title>
<style>body{margin:0;height:3000px}div,button{position:absolute;width:120px;height:60px;background:#ccc}
#b{left:60px;top:60px}#s{left:60px;top:200px}#t{left:400px;top:200px}#m{left:60px;top:340px}#c{left:700px;top:340px}
#cover{left:700px;top:340px;display:none;background:#333}</style>
<button id=b>b</button><div id=s>s</div><div id=t>t</div><button id=m>m</button><button id=c>c</button><div id=cover></div>
<script>
window.got = [];
for (const type of ['pointerover', 'mouseover', 'pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'dblclick', 'touchstart', 'touchend'])
  addEventListener(type, e => { if (e.target.id) got.push(type + ':' + e.target.id); }, true);
let jumped = false, covered = false;
m.addEventListener('pointerover', () => { if (!jumped) { jumped = true; m.style.left = '400px'; } });
c.addEventListener('pointerover', () => {
  if (covered) return;
  covered = true; cover.style.display = 'block';
  setTimeout(() => { cover.style.display = 'none'; }, 600);
});
</script>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = (BUSY if urlsplit(self.path).path == "/busy" else FREE).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def base():
    with LocalServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield "http://127.0.0.1:%d" % server.server_address[1]
        server.shutdown()


def _pause(work: int, period: int) -> float:
    """Seconds: at least the work of the page and a margin, then up to one whole period, so the input falls anywhere in the period and the one before it has been handled."""
    return (work + 20 + random.random() * period) / 1000.0


def _take(page, kind: str) -> list:
    """What the page heard of the inputs of one action, once it has heard one of this kind for each of them."""
    wait_until(lambda: page.evaluate("k => got.filter(e => e[0] === k).length", kind) >= ROUNDS, 30,
               lambda: page.wait_for_timeout(50))
    return page.evaluate("() => got.splice(0)")


def _ours(binary: str, url: str, work: int, period: int) -> dict:
    out = {}
    with InvisiblePlaywright(seed=SEED, pin=PIN, binary_path=binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(url)
        for action in ACTIONS:
            page.mouse.move(300, 200)
            page.evaluate("() => got.splice(0)")
            last = 0
            for i in range(ROUNDS):
                time.sleep(_pause(work, period))
                if action == "wheel":
                    page.mouse.wheel(0, 3 if i % 2 == 0 else -3)
                elif action == "mouse_down":
                    page.mouse.down()
                    time.sleep(_pause(work, period))
                    page.mouse.up()
                else:
                    last = random.choice([spot for spot in range(len(SPOTS)) if spot != last])
                    page.click("#b%d" % last)
            kind = "wheel" if action == "wheel" else "mousedown"
            out[action] = [(delay, first) for type_, delay, first in _take(page, kind) if type_ == kind]
    return out


#: Rounds of one wheel step and one press at a random time, sent from chrome through the widget, as a user's input reaches the browser.
BATCH = """
const [work, period, first, count] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const box = win.gBrowser.selectedBrowser.getBoundingClientRect();
win.focus();
const sleep = ms => new Promise(done => win.setTimeout(done, ms));
const wait = () => sleep(work + 20 + Math.random() * period);
const mouse = (type, x, y, clicks) => win.synthesizeMouseEvent(type, box.x + x, box.y + y, {button: 0, clickCount: clicks, modifiers: 0, inputSource: 1},
  {ignoreRootScrollFrame: false, isDOMEventSynthesized: true, isAsyncEnabled: true});
return (async () => {
  for (let i = first; i < first + count; i++) {
    const x = 300 + i % 97, y = 200 + i % 53, delta = i % 2 === 0 ? 3 : -3;
    mouse("mousemove", x, y, 0);
    await wait();
    win.windowUtils.sendWheelEvent(box.x + x, box.y + y, 0, delta, 0, win.WheelEvent.DOM_DELTA_LINE, 0, 0, delta, win.windowUtils.WHEEL_EVENT_ASYNC_ENABLED);
    await wait();
    mouse("mousedown", x, y, 1);
    await wait();
    mouse("mouseup", x, y, 1);
  }
  return "ok";
})();
"""


def _retail(url: str, work: int, period: int) -> dict:
    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        driver.eval("(window.wrappedJSObject || window).got.length = 0")
        for first in range(0, ROUNDS, 5):
            said = driver.session.call("chrome", "WebDriver:ExecuteScript", {"script": BATCH, "args": [work, period, first, 5]})["value"]
            assert said == "ok", said
        # one wheel step and one press for each round
        wait_until(lambda: driver.eval("(window.wrappedJSObject || window).got.length") >= 2 * ROUNDS, 30, lambda: time.sleep(0.05))
        got = json.loads(driver.eval("JSON.stringify((window.wrappedJSObject || window).got)"))
    wheel = [(delay, first) for type_, delay, first in got if type_ == "wheel"]
    press = [(delay, first) for type_, delay, first in got if type_ == "mousedown"]
    # one retail hand for the two ways a client presses: a press is a press
    return {"wheel": wheel, "mouse_down": press, "locator_click": press}


@pytest.fixture(scope="module", params=sorted(PAGES))
def measured(request, firefox_binary, base):
    work, period = PAGES[request.param]
    url = "%s/busy?w=%d&p=%d" % (base, work, period)
    return request.param, _ours(firefox_binary, url, work, period), _retail(url, work, period)


def _shares(values: list, work: int) -> dict:
    """name -> (how many of the inputs, out of how many)."""
    waited = [first for delay, first in values if delay > AGE_MS]
    return {
        "waited": (len(waited), len(values)),
        "waited over half the work": (sum(delay > work / 2 for delay, _ in values), len(values)),
        "waited over four fifths of the work": (sum(delay > work * 0.8 for delay, _ in values), len(values)),
        "handled after the page's earlier message": (sum(waited), len(waited)),
    }


def _row(arm: str, name: str, action: str, values: list) -> str:
    ordered = sorted(delay for delay, _ in values)
    at = lambda q: ordered[min(len(ordered) - 1, int(q * len(ordered)))]  # noqa: E731
    return "ROW %s %s %s n=%d p10=%.1f p50=%.1f p75=%.1f p90=%.1f max=%.1f message_first=%d/%d" % (
        arm, name, action, len(ordered), at(.10), at(.50), at(.75), at(.90), ordered[-1],
        sum(first for delay, first in values if delay > AGE_MS), sum(delay > AGE_MS for delay, _ in values))


@pytest.mark.parametrize("action", ACTIONS)
def test_an_input_on_a_busy_page_is_as_late_as_on_retail(measured, action, capsys):
    name, ours, retail = measured
    work = PAGES[name][0]
    with capsys.disabled():
        print()
        print(_row("ours", name, action, ours[action]))
        print(_row("retail", name, action, retail[action]))
    assert len(ours[action]) >= ROUNDS * 0.9 and len(retail[action]) >= ROUNDS * 0.9, "inputs the page heard: ours %d, retail %d of %d" % (len(ours[action]), len(retail[action]), ROUNDS)
    theirs = _shares(retail[action], work)
    apart = []
    for what, (hits, total) in _shares(ours[action], work).items():
        their_hits, their_total = theirs[what]
        if total and their_total and judge.two_sided(hits, total, their_hits, their_total) < judge.SIGNIFICANT:
            apart.append("%s: ours %d of %d, retail %d of %d" % (what, hits, total, their_hits, their_total))
    assert not apart, "%s, %s: %s" % (name, action, "; ".join(apart))


def _gestures(page, gesture: str) -> None:
    if gesture == "click":
        page.click("#b")
    elif gesture == "dblclick":
        page.dblclick("#b")
    elif gesture == "hover":
        page.hover("#b")
    elif gesture == "down_and_up":
        page.hover("#b")
        page.mouse.down()
        page.mouse.up()
    elif gesture == "drag":
        page.drag_and_drop("#s", "#t")
    elif gesture == "tap":
        page.tap("#b")
    elif gesture == "moves_under_the_hand":
        page.click("#m")
    elif gesture == "covered_under_the_hand":
        page.click("#c")


_HAND = ["pointerover", "mouseover"]
_PRESS = ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]


def _on(ident: str, types: list) -> list:
    return ["%s:%s" % (type_, ident) for type_ in types]


#: gesture -> the events of its elements, in order: what the client gave before this file was written.
EVENTS = {
    "click": _on("b", _HAND + _PRESS),
    "dblclick": _on("b", _HAND + _PRESS + _PRESS + ["dblclick"]),
    "hover": _on("b", _HAND),
    "down_and_up": _on("b", _HAND + _PRESS),
}


#: gesture -> the event that is the last the page hears of it.
LAST = {"click": "click:b", "dblclick": "dblclick:b", "hover": "mouseover:b", "down_and_up": "click:b", "drag": "mouseup:t", "tap": "click:b",
        "moves_under_the_hand": "click:m", "covered_under_the_hand": "click:c"}


@pytest.fixture(scope="module")
def free_browser(firefox_binary):
    with InvisiblePlaywright(seed=SEED, pin=FREE_PIN, binary_path=firefox_binary, headless=True) as browser:
        yield browser


@pytest.mark.parametrize("gesture", ["click", "dblclick", "hover", "down_and_up", "drag", "tap", "moves_under_the_hand", "covered_under_the_hand"])
def test_a_gesture_on_a_free_page_gives_its_events_in_order(free_browser, base, gesture, capsys):
    context = free_browser.new_context(has_touch=gesture == "tap")
    try:
        page = context.new_page()
        page.goto(base + "/free")
        if gesture in EVENTS:
            page.mouse.move(*START)      # a new page's hand starts anywhere, and a way over another element is an event more
            page.evaluate("() => got.splice(0)")
        began = time.perf_counter()
        _gestures(page, gesture)
        took = time.perf_counter() - began
        wait_until(lambda: LAST[gesture] in page.evaluate("() => got"), 30, lambda: page.wait_for_timeout(50))
        got = page.evaluate("() => got")
    finally:
        context.close()
    # a hand that passes the edge of a button and comes back is over it twice: the first time counts
    got = [event for i, event in enumerate(got) if not (event.startswith(("pointerover", "mouseover")) and event in got[:i])]
    with capsys.disabled():
        print()
        print("ROW gesture %s took=%.2fs %s" % (gesture, took, " ".join(got)))
    if gesture in EVENTS:
        assert got == EVENTS[gesture]
    elif gesture == "drag":
        assert [event for event in got if event.split(":")[0] in ("pointerdown", "mousedown", "pointerup", "mouseup")] == _on("s", ["pointerdown", "mousedown"]) + _on("t", ["pointerup", "mouseup"])
    elif gesture == "tap":
        assert [event for event in got if event.startswith(("touch", "click"))] == _on("b", ["touchstart", "touchend", "click"])
    else:
        target = "m" if gesture == "moves_under_the_hand" else "c"
        pressed = [event for event in got if event.split(":")[0] in ("pointerdown", "mousedown", "pointerup", "mouseup", "click")]
        assert pressed == _on(target, _PRESS), "the press must end on the button and nowhere else: %s" % got

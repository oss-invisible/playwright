"""What the client does takes no number from the counters a page reads.

**Why this file exists.** ``requestAnimationFrame``, ``setTimeout``, ``setInterval`` and ``requestIdleCallback`` hand out numbers that go up by one per
call in a document, so a page that takes one at every frame reads every number that somebody else took in between. The client's own code, in its own
world, took them on the page's window: a hover, a click, a fill and a scroll to an element each cost two numbers of ``requestAnimationFrame``, so any
page could count what was done to it. The engine now gives the client's worlds counters of their own (F515).

**What a person's Firefox gives, which is the expected value here.** No number of ``requestAnimationFrame`` or ``requestIdleCallback``. One number of
``setTimeout`` for each release of the main button with no modifier key: Firefox's own GenAI actor starts a timer in the page's window on every such
``mouseup`` (``browser/components/genai/GenAIChild.sys.mjs``), in retail Firefox too.

**The control of the instrument** is its first step: ``evaluate`` calls a function of the page, ``numbers()``, which takes one number of each counter
with the page's own functions, so the page's loop does see them as taken by somebody else.

**Two things that stay as they were** for a page that mixes with client code in one document, because the client's numbers are larger than any of its
own: a frame the page cancels stays cancelled, and an idle callback of the page runs after one of the client.

**Not held here:** frames and workers. The page of this file is a single document.
"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

# At every frame the page takes one number of each counter and adds up the ones it did not take itself. ``setTimeout`` and ``setInterval`` share
# one counter. The listeners take no number.
PAGE = """<!doctype html><meta charset=utf-8><title>counters</title>
<body style="margin:0;height:4000px">
<style>button,input,div{position:absolute;left:40px;width:300px;height:60px}</style>
<button id=b style="top:40px">button</button>
<input id=i style="top:140px">
<div id=h style="top:240px">hover me</div>
<button id=far style="top:3000px">far</button>
<script>
var ticks = 0;
var taken = {raf: 0, timer: 0, idle: 0};
var released = [];
const last = {};
function nothing() {}
function read(kind, number) {
  if (kind in last) taken[kind] += number - last[kind] - 1;
  last[kind] = number;
}
function numbers() {
  const frame = requestAnimationFrame(nothing); cancelAnimationFrame(frame);
  const timer = setTimeout(nothing, 60000); clearTimeout(timer);
  const idle = requestIdleCallback(nothing); cancelIdleCallback(idle);
  return {raf: frame, timer: timer, idle: idle};
}
var late = [];
var idled = false;
function askAFrame() { requestAnimationFrame(nothing); }
function askAFrameAndCancelIt() { const n = requestAnimationFrame(() => late.push("cancelled")); cancelAnimationFrame(n); return n; }
function askAnIdleCallback() { return requestIdleCallback(() => { idled = true; }); }
function tick() {
  const own = numbers();
  for (const kind in own) read(kind, own[kind]);
  read("raf", requestAnimationFrame(tick));
  ticks++;
}
addEventListener("mouseup", e => {
  if (!e.button && !e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) released.push(e.target.id);
}, true);
tick();
</script>
"""

#: What the client is asked to do, in this order (the elements in view first, then the one far below, then back), and the releases of the main
#: button the page gets from each.
ACTIONS = [
    ("hover", lambda page: page.locator("#h").hover(), []),
    ("click", lambda page: page.locator("#b").click(), ["b"]),
    ("fill", lambda page: page.locator("#i").fill("hello"), []),
    ("press_sequentially", lambda page: page.locator("#i").press_sequentially("ab"), []),
    ("wait_for_selector", lambda page: page.wait_for_selector("#h"), []),
    ("wait_for_function", lambda page: page.wait_for_function("() => document.title === 'counters'"), []),
    ("mouse.click", lambda page: page.mouse.click(190, 70), ["b"]),
    ("click out of view", lambda page: page.locator("#far").click(), ["far"]),
    ("scroll_into_view_if_needed", lambda page: page.locator("#b").scroll_into_view_if_needed(), []),
]


class _Page(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()
    server.server_close()


def _wait_for_two_frames(page):
    """Whatever was taken before this call is in ``taken`` once two more frames of the page have run."""
    page.wait_for_function("seen => ticks >= seen + 2", arg=page.evaluate("ticks"))


def _read(page):
    _wait_for_two_frames(page)
    return page.evaluate("({raf: taken.raf, timer: taken.timer, idle: taken.idle, released: released.slice()})")


def _moved(page, action):
    """-> (the numbers of each counter that the page did not take during `action`, the releases the page got from it)."""
    before = _read(page)
    action(page)
    after = _read(page)
    numbers = {kind: after[kind] - before[kind] for kind in ("raf", "timer", "idle")}
    return numbers, after["released"][len(before["released"]):]


@pytest.mark.e2e
def test_what_the_client_does_takes_no_number_the_page_can_count(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(site)
        # The control of the instrument: one number of each counter that the page's own loop did not take.
        one_each, _ = _moved(page, lambda p: p.evaluate("numbers()"))
        assert one_each == {"raf": 1, "timer": 1, "idle": 1}

        moved, releases = {}, {}
        for name, action, _ in ACTIONS:
            moved[name], releases[name] = _moved(page, action)
        typed = page.locator("#i").input_value()

    # The control of the actions: each one reached the page.
    assert releases == {name: expected for name, _, expected in ACTIONS}
    assert typed == "helloab"
    # One timer per release is Firefox's own; nothing else moves.
    assert moved == {name: {"raf": 0, "timer": len(expected), "idle": 0} for name, _, expected in ACTIONS}


@pytest.mark.e2e
def test_a_frame_the_page_cancels_stays_cancelled_after_frames_of_the_client(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(site)
        # In one task, so no frame runs in between: a frame of the page, sixteen of the client, one of the page that the page cancels.
        mine, theirs = page.evaluate("""() => {
            askAFrame();
            const mine = [];
            for (let i = 0; i < 16; i++) mine.push(requestAnimationFrame(() => {}));
            return [mine, askAFrameAndCancelIt()];
        }""")
        _wait_for_two_frames(page)
        ran = page.evaluate("late.slice()")

    assert ran == []
    # The control of the instrument: the client's frames, asked first, have larger numbers than the page's, asked after them.
    assert min(mine) > theirs


@pytest.mark.e2e
def test_an_idle_callback_of_the_page_runs_after_one_of_the_client(firefox_binary, site):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4242, binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_page()
        page.goto(site)
        mine, theirs = page.evaluate("""() => {
            const mine = requestIdleCallback(() => {});
            return [mine, askAnIdleCallback()];
        }""")
        page.wait_for_function("() => idled")

    # The control of the instrument: the client's callback, asked first, has a larger number than the page's.
    assert mine > theirs

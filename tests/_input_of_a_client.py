"""What the two files of the input e2e share: the page that hears, the documents a command follows as early as a client can, and the judgment on the ages."""
from __future__ import annotations

from contextlib import contextmanager

from _fission_frames import Sites, wait_frame
from _input_clock import instant_read
from _waits import wait_until

DEADLINE_S = 30.0
#: Two readings of a time are one within this share (the rounding of the clock of a page among what makes them differ).
MARGIN = 0.05
KINDS = ("keydown", "keyup", "mousemove", "mousedown", "mouseup", "click", "wheel")

#: (place, command). "top": the document of the tab. "frame": a frame of another site that loads with it. "born": one made long after the document of the tab began to take
#: input. The wheel is judged on the document of the tab alone: a notch over a frame that takes no input yet scrolls in the compositor and the frame does not hear it, on
#: retail as here.
CELLS = [("top", "key"), ("top", "move"), ("top", "click"), ("top", "wheel"),
         ("frame", "key"), ("frame", "move"), ("frame", "click"),
         ("born", "key"), ("born", "move"), ("born", "click")]

#: command -> {event it makes: how many, None for at least one}
MAKES = {"key": {"keydown": 1, "keyup": 1}, "move": {"mousemove": None},
         "click": {"mousedown": 1, "mouseup": 1, "click": 1}, "wheel": {"wheel": 1}}

#: ``heard[type]`` is ``[how many, the smallest age at birth, the smallest age at receipt]``: the ``timeStamp`` of the event and the clock of the page when its
#: listener runs, each from the response. They differ for an input of the system that waited in the queue of a busy document. The first of each type is also told to
#: the server, which is how a reference driven by the system is read.
PAGE = """<!doctype html><meta charset=utf-8><title>input</title><script>
window.heard = {};
const query = new URLSearchParams(location.search);
const run = query.get('run');
const rested = Number(query.get('rested') ?? NaN);
const response = performance.getEntriesByType('navigation')[0].responseStart;
for (const type of ['keydown', 'keyup', 'mousemove', 'mousedown', 'mouseup', 'click', 'wheel'])
  addEventListener(type, e => {
    if (type === 'mousemove' && Math.abs(e.clientX - rested) <= 3) return;
    const born = e.timeStamp - response;
    const received = performance.now() - response;
    const seen = window.heard[type];
    if (seen) { seen[0]++; seen[1] = Math.min(seen[1], born); seen[2] = Math.min(seen[2], received); return; }
    window.heard[type] = [1, born, received];
    navigator.sendBeacon('/got?run=' + run + '&type=' + type + '&born=' + born + '&received=' + received);
  }, {capture: true, passive: true});
</script><body style='margin:0;overflow:hidden'><input id=k style='position:absolute;left:10px;top:250px'>"""

FRAME_STYLE = "position:absolute;left:0;top:0;width:400px;height:300px;border:0"

APPEND_JS = """([src, style]) => new Promise(done => {
  const frame = document.createElement('iframe');
  frame.style.cssText = style;
  frame.onload = () => done();
  frame.src = src;
  document.body.appendChild(frame);
})"""

#: Two frames of the document: what was added to it is on the screen.
PAINTED_JS = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done())))"


def routes(sites) -> None:
    def with_frame(request) -> str:
        return PAGE + "<iframe src='%s' style='%s'></iframe>" % (sites.url("B", "/page") + "?" + request.path.partition("?")[2], FRAME_STYLE)

    for site in ("A", "B"):
        sites.route(site, "/got", "")
        sites.route(site, "/page", PAGE)
    sites.route("A", "/outer", with_frame)


@contextmanager
def input_sites():
    """The fake sites with these pages routed: what asks for an address and what registers it are in one module."""
    with Sites() as sites:
        routes(sites)
        yield sites


def _query(run, rested) -> str:
    return "?run=%s" % run + ("" if rested is None else "&rested=%d" % rested)


def _load(page, sites, place: str, run: int, rested):
    """A new document in ``place``, as early as a command can follow it: the frame that is to hear the input."""
    if place == "top":
        page.goto(sites.url("A", "/page") + _query(run, rested), wait_until="commit")
        return page.main_frame
    path = "/page" + _query(run, rested)
    if place == "frame":
        page.goto(sites.url("A", "/outer") + _query(run, rested))
    else:
        page.goto(sites.url("A", path))
        page.wait_for_function("() => performance.now() - performance.getEntriesByType('navigation')[0].responseStart > 500")
        page.evaluate(APPEND_JS, [sites.url("B", path), FRAME_STYLE])
    frame = wait_frame(page, sites.origin["B"], path, seconds=DEADLINE_S)
    # A frame of another site is under the pointer only once it has painted and the document of the tab has composited it: until then a move over it goes to the
    # document of the tab or is dropped, and the frame never hears it, on retail as here. So the frame paints first, then the document of the tab.
    # Source, on retail Firefox 162: a move made before the frame had painted reached the outer document 14 times of 24, nobody 9 times and the frame once, and
    # after the paint always the frame (run 52099416303); with these two waits 31,703 moves of 31,703 reached the frame (run 52100074717).
    # Cost: for "frame" the command of the client leaves about 4 frames later.
    frame.evaluate(PAINTED_JS)
    page.evaluate(PAINTED_JS)
    return frame


def _command(page, frame, place: str, command: str, point) -> None:
    if command == "key":
        if place == "top":
            page.keyboard.press("a")
        else:
            frame.locator("#k").press("a")
    elif command == "move":
        page.mouse.move(*point)
    elif command == "click":
        page.mouse.click(*point)
    else:
        page.mouse.wheel(0, 100)


def run_loads(page, sites, place: str, command: str, loads: int, first: int, pointer: list) -> list:
    """``loads`` documents with one command each: ``[(event, age at birth, age at receipt)]``. An event that never arrives, or arrives twice, is red here.
    ``pointer`` holds where the client left the pointer of this page (``None``: it never moved)."""
    if command == "wheel":
        page.mouse.move(100, 120)     # a wheel turns where the pointer is
        pointer[0] = 100
    ages = []
    makes = MAKES[command]
    for run in range(first, first + loads):
        frame = _load(page, sites, place, run, pointer[0])
        x = 100 + 10 * (run % 7)
        x += 100 if x == pointer[0] else 0     # a move to the point where the pointer rests is no move
        _command(page, frame, place, command, (x, 120))
        if command in ("move", "click"):
            pointer[0] = x

        def heard(frame=frame) -> dict:
            return frame.evaluate("() => window.heard || {}")

        arrived = wait_until(lambda heard=heard: all(heard().get(kind, [0])[0] >= (count or 1) for kind, count in makes.items()),
                             DEADLINE_S, lambda: page.wait_for_timeout(50))
        got = heard()
        assert arrived, "input lost (%s, %s, load %d): the page heard %r" % (place, command, run, got)
        for kind, count in makes.items():
            assert count is None or got[kind][0] == count, "%s heard %d times for one command (%s, %s, load %d)" % (kind, got[kind][0], place, command, run)
            ages.append((kind, got[kind][1], got[kind][2]))
    return ages


def heard_too_early(events: list, floor: float) -> list:
    """Of ``[(event, age at birth, age at receipt)]`` of input born from the client, the ten earliest that come before a user could be heard: received before
    ``floor``, or stamped before ``floor`` by more than the step of the clock of the stamps (``_input_clock``)."""
    earliest_stamp = instant_read(floor)[0]
    return sorted((round(received, 1), round(born, 1), kind) for kind, born, received in events if received < floor or born < earliest_stamp)[:10]


def too_early(ages: list, floor: float) -> list:
    """Of ``[(event, age)]``, the ten earliest below ``floor``."""
    return sorted((round(age, 1), kind) for kind, age in ages if age < floor * (1 - MARGIN))[:10]

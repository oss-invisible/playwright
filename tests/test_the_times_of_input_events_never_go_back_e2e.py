"""The `timeStamp` of the input events of a document never goes back, and never
is after the handler that reads it ([F418]).

A system hands its input events to a browser in the order of their times: on
retail Windows Firefox a `keydown` after a click never has a `timeStamp` below
that of the click. Ours did, up to 8 ms (Linux 14 times in 50, Windows 5 in 50,
retail 0): every event draws its own latency, and the mouse was born in the
parent process while the key was born in the content process, each with an order
of births of its own. A page reads it with one listener for both events.

Clicks, keys and wheel turns are driven one right after the other, in the top
document and in a frame of another site (another process), with the humanized
timing that is the default.
"""
from __future__ import annotations

import pytest

from _fission_frames import Sites, assert_other_process

pytestmark = pytest.mark.e2e

#: Times each document gets: click, key, click, key, click, wheel, key. In each of the two documents that is 200 pairs click->key,
#: 299 key->click, 100 click->wheel and 100 wheel->key.
ROUNDS = 100

KINDS = ("mousedown", "mouseup", "click", "keydown", "keyup", "wheel")

LISTEN = """<script>window.__r = [];
for (const t of ['mousedown', 'mouseup', 'click', 'keydown', 'keyup', 'wheel'])
  addEventListener(t, e => { window.__r.push([t, e.timeStamp, performance.now()]); }, {capture: true, passive: true});
</script>"""

STYLE = ("<!doctype html><meta charset=utf-8><style>html,body{margin:0;width:100%;height:100%;overflow:hidden}"
         "iframe{position:absolute;left:0;top:0;width:300px;height:220px;border:0}</style>")


def times_that_go_back(rows):
    """The pairs of consecutive events, in the order the document got them, whose time goes back."""
    return [(a[0], b[0], b[1] - a[1]) for a, b in zip(rows, rows[1:]) if b[1] < a[1]]


def the_table(rows):
    """Per pair of consecutive events, how many times the second is born before the first, of how many; and per event, how far behind the handler it
    is born (median and largest, in ms). The assertion carries it, so a red run says which pairs and by how much."""
    pairs = {}
    for a, b in zip(rows, rows[1:]):
        seen = pairs.setdefault(a[0] + ">" + b[0], [0, 0, 0.0])
        seen[1] += 1
        if b[1] < a[1]:
            seen[0] += 1
            seen[2] = min(seen[2], b[1] - a[1])
    behind = {}
    for kind in KINDS:
        of_kind = sorted(r[2] - r[1] for r in rows if r[0] == kind)
        if of_kind:
            behind[kind] = (round(of_kind[len(of_kind) // 2], 1), round(of_kind[-1], 1))
    lines = ["pair %s: %d of %d back, worst %.1f" % (name, n, total, worst) for name, (n, total, worst) in sorted(pairs.items())]
    lines += ["behind the handler %s: median %s max %s" % ((kind,) + behind[kind]) for kind in KINDS if kind in behind]
    return "\n".join(lines)


def test_the_judge_sees_a_key_that_is_born_before_its_click():
    rows = [["mouseup", 100.0, 101.0], ["click", 100.0, 101.0], ["keydown", 93.0, 104.0], ["keyup", 180.0, 181.0]]
    assert times_that_go_back(rows) == [("click", "keydown", -7.0)]
    assert times_that_go_back(rows[:2]) == []


def test_the_times_of_clicks_keys_and_wheel_turns_never_go_back_in_a_document_or_in_a_frame_of_another_site(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    seen = {}
    with Sites() as sites:
        sites.route("B", "/frame", STYLE + "<body>" + LISTEN)
        sites.route("A", "/top", STYLE + LISTEN + '<body><iframe src="%s"></iframe>' % sites.url("B", "/frame"))
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/top"), wait_until="load")
            frame = page.frames[1]
            assert frame.url.startswith(sites.origin["B"]), frame.url
            assert_other_process(page.main_frame, frame)
            # the frame is at (0, 0), 300 by 220: a point outside it is the top document's
            for name, document, x, y in (("top", page.main_frame, 400, 100), ("frame", frame, 100, 100)):
                page.mouse.move(x, y)
                document.evaluate("() => { window.__r.length = 0; }")
                for turn in range(ROUNDS):
                    for key in ("a", "b"):
                        page.mouse.down()
                        page.mouse.up()
                        page.keyboard.press(key)
                    page.mouse.down()
                    page.mouse.up()
                    page.mouse.wheel(0, 10)
                    # a wheel is not answered by its command: the next act waits until the document has it
                    document.wait_for_function("n => window.__r.filter(r => r[0] === 'wheel').length >= n", arg=turn + 1)
                    page.keyboard.press("c")
                seen[name] = document.evaluate("() => window.__r.slice()")

    tables = "".join("\n[%s]\n%s" % (name, the_table(rows)) for name, rows in seen.items())
    print(tables)
    for name, rows in seen.items():
        counts = {kind: sum(1 for r in rows if r[0] == kind) for kind in KINDS}
        assert counts == {"mousedown": 3 * ROUNDS, "mouseup": 3 * ROUNDS, "click": 3 * ROUNDS,
                          "keydown": 3 * ROUNDS, "keyup": 3 * ROUNDS, "wheel": ROUNDS}, (name, counts)
    for name, rows in seen.items():
        back = times_that_go_back(rows)
        assert not back, "%s: %d events born before the one before them, the first %s%s" % (name, len(back), back[:8], tables)
        late = [(r[0], r[1] - r[2]) for r in rows if r[1] > r[2]]
        assert not late, "%s: %d events born after their handler ran, the first %s%s" % (name, len(late), late[:8], tables)

"""A key for a page that is not in front reaches the frame that has its focus, and no document above it, as on retail.

The automation names a page and the browser brings its window forward first. The focus of a frame of another process comes back to the parent one round trip after that: a key sent meanwhile went to the
document of the top, where a page reads a ``keydown`` whose target is its ``<iframe>``. A retail Firefox never dispatches that: the system's keys start after the focus is where it was.

Four windows of one browser, each a page with a frame of another site that holds a frame of a third one, so the deepest field is two processes down. The commands go over the windows one after the other, so
each one brings its page forward. Every document listens in the capture phase and notes a ``keydown`` whose target is not the field.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites, launch

pytestmark = pytest.mark.e2e

WINDOWS = 4
ROUNDS = 3
FIELDS = ("top", "mid", "deep")

LISTEN = """<script>
window.strays = [];
addEventListener('keydown', e => { if (e.target.tagName !== 'INPUT') window.strays.push(e.target.tagName + ' ' + e.key); }, true);
</script>"""
TOP = "<!doctype html><meta charset=utf-8>" + LISTEN + "<input id=top value=top><iframe src='%s' width=400 height=200></iframe>"
MID = "<!doctype html><meta charset=utf-8>" + LISTEN + "<input id=mid value=mid><iframe src='%s' width=300 height=100></iframe>"
DEEP = "<!doctype html><meta charset=utf-8>" + LISTEN + "<input id=deep value=deep>"


def _scope(page, name):
    scope = page
    if name in ("mid", "deep"):
        scope = scope.frame_locator("iframe")
    if name == "deep":
        scope = scope.frame_locator("iframe")
    return scope


def _field(page, name):
    return _scope(page, name).locator("#" + name)


def _state(pages):
    return {(i, name): _field(page, name).input_value() for i, page in enumerate(pages) for name in FIELDS}


def _strays(pages):
    return [(i, name, got) for i, page in enumerate(pages) for name in FIELDS
            for got in _scope(page, name).locator("body").evaluate("() => window.strays")]


def _plan():
    # every round goes over the windows in another order and starts from another depth, so no command finds its window in front
    for r in range(ROUNDS):
        for k in range(WINDOWS):
            i = (k * (r % 2 * 2 - 1) + r) % WINDOWS
            yield i, FIELDS[(r + k + 2) % 3], "w%dr%d" % (i, r)


@pytest.mark.parametrize("humanize", [False, True])
@pytest.mark.parametrize("command", ["fill", "type", "press", "focus_then_keyboard"])
def test_the_keys_of_a_window_brought_forward_reach_its_focused_frame(firefox_binary, command, humanize):
    with Sites() as sites, launch(firefox_binary, humanize=humanize) as browser:
        sites.route("C", "/deep", DEEP)
        sites.route("B", "/mid", MID % sites.url("C", "/deep"))
        sites.route("A", "/top", TOP % sites.url("B", "/mid"))
        pages = [browser.new_page() for _ in range(WINDOWS)]
        for page in pages:
            page.goto(sites.url("A", "/top"))
            _field(page, "deep").wait_for()
        expected = _state(pages)
        wrong = []
        for step, (i, name, value) in enumerate(_plan()):
            field = _field(pages[i], name)
            if command == "fill":
                field.fill(value)
            elif command == "type":
                field.press_sequentially(value)
            elif command == "press":
                value = "abcdefghijkl"[step]
                field.press(value)
            else:
                # the focus is put there while another window is in front, and only the keyboard brings this one forward
                field.focus()
                _field(pages[(i + 1) % WINDOWS], "top").focus()
                pages[i].keyboard.type(value)
            seen = _state(pages)
            got = seen[(i, name)]
            # the text is all in the field (fill replaces what it held, a key adds to it) and no other field changed
            landed = got == value if command == "fill" else got.replace(value, "", 1) == expected[(i, name)]
            others = [(key, seen[key]) for key in expected if key != (i, name) and seen[key] != expected[key]]
            if not landed or others:
                wrong.append((step, (i, name), got, others))
            expected = seen
        strays = _strays(pages)
        assert not strays, "a keydown above the focused field (window, document, target and key): %r" % strays[:20]
        assert not wrong, "(step, field commanded, its value, other fields that changed): %r" % wrong[:20]

"""PROBE, not for merge: where the keys of a `fill` in a cross-origin frame go."""
from __future__ import annotations

import pytest
from _fission_frames import Sites

pytestmark = pytest.mark.e2e

TOP = "<!doctype html><meta charset=utf-8><input id=top value=top><iframe src='%s' width=400 height=200></iframe>"
MID = "<!doctype html><meta charset=utf-8><input id=mid value=mid><iframe src='%s' width=300 height=100></iframe>"
DEEP = "<!doctype html><meta charset=utf-8><input id=deep value=deep>"

TRACE = """(() => {
  window.__t = [];
  for (const type of ['keydown', 'beforeinput', 'input', 'focus', 'blur', 'select', 'selectionchange'])
    addEventListener(type, e => window.__t.push([
      performance.timeOrigin + performance.now(), type, e.key ?? e.data ?? '',
      (e.target && (e.target.id || e.target.nodeName)) || 'window', document.hasFocus()]), true);
})()"""


def _field(page, name):
    scope = page
    if name in ("mid", "deep"):
        scope = scope.frame_locator("iframe")
    if name == "deep":
        scope = scope.frame_locator("iframe")
    return scope.locator("#" + name)


@pytest.mark.parametrize("humanize", [False, True])
@pytest.mark.parametrize("windows", [1, 4])
def test_where_the_keys_go(firefox_binary, windows, humanize):
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites, InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=humanize) as browser:
        sites.route("C", "/deep", DEEP)
        sites.route("B", "/mid", MID % sites.url("C", "/deep"))
        sites.route("A", "/top", TOP % sites.url("B", "/mid"))
        pages = [browser.new_page() for _ in range(windows)]
        for page in pages:
            page.add_init_script(TRACE)
            page.goto(sites.url("A", "/top"))
        wrong, total = [], 0
        for step, name in enumerate(["deep", "mid", "top", "deep", "deep", "top", "mid", "deep"]):
            i = step % windows
            value = "w%d-s%d" % (i, step)
            for page in pages:
                for frame in page.frames:
                    frame.evaluate("window.__t = []")
            _field(pages[i], name).fill(value)
            total += 1
            seen = _field(pages[i], name).input_value()
            if seen != value:
                events = []
                for w, page in enumerate(pages):
                    for frame in page.frames:
                        events += [(t, w, frame.url.rsplit("/", 1)[-1], kind, key, target, has)
                                   for t, kind, key, target, has in frame.evaluate("window.__t")]
                events.sort()
                start = events[0][0] if events else 0
                trace = ["%.0f w%d %s %s %r %s %s" % ((e[0] - start,) + e[1:]) for e in events[:60]]
                wrong.append((step, name, value, seen, trace))
        for step, name, value, seen, trace in wrong[:3]:
            print("K55 step=%d field=%s wanted=%r seen=%r" % (step, name, value, seen))
            for line in trace:
                print("K55   " + line)
        assert not wrong, "%d of %d fills wrong: %r" % (len(wrong), total, [w[:4] for w in wrong])

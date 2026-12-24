"""PROBE, not for merge: `fill` in a nested cross-origin frame with several windows writes into that field and into no other one."""
from __future__ import annotations

import asyncio

import pytest
from _fission_frames import Sites, launch

pytestmark = pytest.mark.e2e

WINDOWS = 4
ROUNDS = 6
FIELDS = ("top", "mid", "deep")

TOP = "<!doctype html><meta charset=utf-8><input id=top value=top><iframe src='%s' width=400 height=200></iframe>"
MID = "<!doctype html><meta charset=utf-8><input id=mid value=mid><iframe src='%s' width=300 height=100></iframe>"
DEEP = "<!doctype html><meta charset=utf-8><input id=deep value=deep>"


def _routes(sites):
    sites.route("C", "/deep", DEEP)
    sites.route("B", "/mid", MID % sites.url("C", "/deep"))
    sites.route("A", "/top", TOP % sites.url("B", "/mid"))


def _field(page, name):
    scope = page
    if name in ("mid", "deep"):
        scope = scope.frame_locator("iframe")
    if name == "deep":
        scope = scope.frame_locator("iframe")
    return scope.locator("#" + name)


def _state(pages):
    return {(i, name): _field(page, name).input_value() for i, page in enumerate(pages) for name in FIELDS}


def _plan():
    # every round goes over the windows in another order and starts from another depth; the first fill of a window that was
    # just left goes to the deepest frame
    for r in range(ROUNDS):
        for k in range(WINDOWS):
            i = (k * (r % 2 * 2 - 1) + r) % WINDOWS
            yield i, FIELDS[(r + k + 2) % 3], "w%d-r%d" % (i, r)


@pytest.mark.parametrize("focused_first", [None, "top", "mid"])
def test_fill_lands_in_its_field_one_after_the_other(firefox_binary, focused_first):
    with Sites() as sites, launch(firefox_binary) as browser:
        _routes(sites)
        pages = [browser.new_page() for _ in range(WINDOWS)]
        for page in pages:
            page.goto(sites.url("A", "/top"))
        if focused_first:
            for page in pages:
                _field(page, focused_first).focus()
        expected = _state(pages)
        wrong = []
        for step, (i, name, value) in enumerate(_plan()):
            _field(pages[i], name).fill(value)
            expected[(i, name)] = value
            seen = _state(pages)
            wrong += [(step, (i, name), field, seen[field]) for field in expected if seen[field] != expected[field]]
            expected = seen
        assert not wrong, "(step, filled, field that differs, its value): %r" % wrong[:20]


def test_fill_lands_in_its_field_all_windows_at_once(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def run(sites):
        async with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            pages = [await browser.new_page() for _ in range(WINDOWS)]
            for page in pages:
                await page.goto(sites.url("A", "/top"))
            wrong = []
            for r in range(ROUNDS):
                names = [FIELDS[(r + i) % 3] for i in range(WINDOWS)]
                await asyncio.gather(*(_field(page, names[i]).fill("w%d-r%d" % (i, r)) for i, page in enumerate(pages)))
                for i, page in enumerate(pages):
                    for name in FIELDS:
                        value = await _field(page, name).input_value()
                        done = [q for q in range(r + 1) if FIELDS[(q + i) % 3] == name]
                        want = "w%d-r%d" % (i, done[-1]) if done else name
                        if value != want:
                            wrong.append((r, i, name, value, want))
            return wrong

    with Sites() as sites:
        _routes(sites)
        wrong = asyncio.run(run(sites))
    assert not wrong, "(round, window, field, value, wanted): %r" % wrong[:20]

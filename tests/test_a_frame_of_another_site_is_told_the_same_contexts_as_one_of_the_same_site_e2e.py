"""A frame of another site lives in another process, and the client hears the same
contexts for it as for a frame of another origin of the page's own site, which
stays in the page's process: the initial about:blank and the document. A frame of
the page's own origin hears one: its document takes the window of the initial
about:blank (Gecko, ``nsGlobalWindowOuter::WouldReuseInnerWindow``: an uncommitted
initial document and the same origin).

The process of a frame of another site starts on a transient about:blank of its
own, which no script of the page sees. Contexts announced for it could be taken
by the client and lost under its evaluate.
"""
from __future__ import annotations

import asyncio

import pytest

pytestmark = pytest.mark.e2e

TOP = "http://site.test/"
ATTACH = """url => new Promise(done => {
  const frame = document.createElement('iframe');
  frame.onload = () => done();
  frame.src = url;
  document.body.appendChild(frame);
})"""


def _record(monkeypatch):
    from invisible_core.juggler.injected import InjectedScript

    seen = []
    handle = InjectedScript._on_event

    def on_event(self, method, params):
        seen.append((method, params))
        handle(self, method, params)

    monkeypatch.setattr(InjectedScript, "_on_event", on_event)
    return seen


def _main_contexts(seen):
    """Per attached child frame, in the order of their attaching: the number of
    contexts of the page's own world announced for it."""
    frames = [p["frameId"] for m, p in seen
              if m == "Page.frameAttached" and p.get("parentFrameId")]
    return [sum(1 for m, p in seen
                if m == "Runtime.executionContextCreated"
                and (p.get("auxData") or {}).get("frameId") == frame
                and not (p.get("auxData") or {}).get("name"))
            for frame in frames]


def _drive(firefox_binary, body):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def go():
        async with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
            context = await browser.new_context()

            async def serve(route):
                url = route.request.url
                if url.endswith("/nothing"):
                    await route.fulfill(status=204, body="")
                elif not url.endswith("/held"):
                    await route.fulfill(content_type="text/html", body="<!doctype html><body>x</body>")

            await context.route("http://*.test/**", serve)
            await body(context)

    asyncio.run(go())


async def _page(context):
    page = await context.new_page()
    await page.goto(TOP)
    return page


async def _attach_and_read(page, url):
    await page.evaluate(ATTACH, url)
    return await page.frames[-1].evaluate("() => location.href")


def test_the_contexts_of_a_frame_do_not_depend_on_its_site(firefox_binary, monkeypatch):
    seen = _record(monkeypatch)

    async def body(context):
        page = await _page(context)
        assert await _attach_and_read(page, TOP + "same") == TOP + "same"
        assert await _attach_and_read(page, "http://sub.site.test/child") == "http://sub.site.test/child"
        assert await _attach_and_read(page, "http://other.test/child") == "http://other.test/child"
        counts = _main_contexts(seen)
        # same origin, same site of another origin, another site
        assert counts == [1, 2, 2], (counts, seen)

    _drive(firefox_binary, body)


def test_every_frame_answers_right_after_it_attaches_in_two_pages_at_once(firefox_binary):
    async def body(context):
        async def one(page):
            for turn in range(10):
                url = "http://other%d.test/child" % turn
                assert await _attach_and_read(page, url) == url

        await asyncio.gather(one(await _page(context)), one(await _page(context)))

    _drive(firefox_binary, body)


def test_a_frame_of_another_site_that_gets_no_document_keeps_its_blank(firefox_binary):
    async def body(context):
        page = await _page(context)
        # A 204 that answers the navigation of a frame is told as a failed request and no
        # response, by the stock client too.
        async with page.expect_event("requestfailed",
                                     lambda request: request.url == "http://other.test/nothing") as told:
            await page.evaluate("url => { const f = document.createElement('iframe'); f.src = url; "
                                "document.body.appendChild(f); }", "http://other.test/nothing")
        assert (await told.value).failure == "NS_BINDING_ABORTED"
        assert await page.frames[-1].evaluate("() => location.href") == "about:blank"

    _drive(firefox_binary, body)


def test_a_frame_of_another_site_that_leaves_before_its_document_leaves_no_call_waiting(firefox_binary):
    from invisible_playwright.async_api import Error

    async def body(context):
        page = await _page(context)
        async with page.expect_request("http://other.test/held"):
            await page.evaluate("url => { const f = document.createElement('iframe'); f.src = url; "
                                "document.body.appendChild(f); }", "http://other.test/held")
        frame = page.frames[-1]
        call = asyncio.create_task(frame.evaluate("() => new Promise(() => {})"))
        await page.evaluate("() => document.querySelector('iframe').remove()")
        with pytest.raises(Error):
            await asyncio.wait_for(call, 30)
        assert await page.evaluate("1") == 1

    _drive(firefox_binary, body)

"""A selector engine of the caller's is refused where it is asked, with a real browser: by `selectors.register()` of this package's client,
before and after a context exists, and by the server of `launch_server()` for a client that only speaks the protocol, as a standard Playwright
client does with the `selectorEngines` of a new context and with `registerSelectorEngine`.

The page and the context that follow the refusal work as before.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from websockets.asyncio.client import connect

from invisible_playwright import InvisiblePlaywright
from invisible_playwright.sync_api import Error

pytestmark = pytest.mark.e2e

SOURCE = "({query: (root, selector) => root.querySelector(selector), queryAll: (root, s) => []})"
ENGINE = {"name": "tag", "source": SOURCE}


def test_register_is_refused_by_the_client(firefox_binary):
    launcher = InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, timezone="America/New_York", locale="en-US")
    with launcher as browser:
        with pytest.raises(Error, match="selectors.register\\(\\) is not supported"):
            launcher._pw.selectors.register("tag", script=SOURCE)
        page = browser.new_page()
        page.set_content("<button>go</button>")
        with pytest.raises(Error, match="selectors.register\\(\\) is not supported"):
            launcher._pw.selectors.register("tag", script=SOURCE)
        assert page.locator("button").inner_text() == "go"


async def _drive(endpoint):
    objects = {}
    async with connect(endpoint, max_size=None) as ws:
        counter = [0]

        async def call(guid, method, params=None):
            counter[0] += 1
            await ws.send(json.dumps({"id": counter[0], "guid": guid, "method": method, "params": params or {}, "metadata": {}}))
            while True:
                message = json.loads(await ws.recv())
                if message.get("method") == "__create__":
                    objects[message["params"]["guid"]] = message["params"]
                if message.get("id") == counter[0]:
                    return message

        await call("", "initialize", {"sdkLanguage": "python"})
        browser = [g for g, p in objects.items() if p["type"] == "Browser"][0]
        refused_context = await call(browser, "newContext", {"selectorEngines": [ENGINE]})
        context = (await call(browser, "newContext", {"selectorEngines": []}))["result"]["context"]["guid"]
        refused_register = await call(context, "registerSelectorEngine", {"selectorEngine": ENGINE})
        page = await call(context, "newPage", {})
        await call(context, "close", {})
        return refused_context, refused_register, page


def test_the_server_refuses_a_client_that_brings_an_engine(firefox_binary):
    from invisible_playwright._juggler.remote import launch_server
    server = launch_server(headless=True, binary_path=firefox_binary, locale="en-US", timezone="Europe/Rome")
    try:
        refused_context, refused_register, page = asyncio.run(asyncio.wait_for(_drive(server.ws_endpoint), 120))
    finally:
        server.close()
    for message in (refused_context, refused_register):
        assert "selectors.register() is not supported" in message.get("error", {}).get("error", {}).get("message", ""), message
    assert "error" not in page, page

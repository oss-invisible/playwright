"""A cookie added with no SameSite, Lax, None with Secure or None without Secure is read by the page and sent to the server, also after
``add_cookies(context.cookies())``.

``cookies()`` gives a cookie with no attribute as "None", and Firefox refuses SameSite=None without Secure. The server is a route: no network.
"""
from __future__ import annotations

import pytest

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

SITE = "https://cookies.test/"
NAMES = {"absent", "lax", "none_secure", "none_plain"}


def _cookies():
    base = {"value": "1", "domain": "cookies.test", "path": "/"}
    return [dict(base, name="absent"), dict(base, name="lax", sameSite="Lax"),
            dict(base, name="none_secure", sameSite="None", secure=True), dict(base, name="none_plain", sameSite="None", secure=False)]


def _names(header):
    return {pair.split("=")[0].strip() for pair in header.split(";") if pair.strip()}


def test_each_samesite_reaches_the_page_and_the_server_before_and_after_a_round_trip(firefox_binary):
    with InvisiblePlaywright(seed=7, binary_path=firefox_binary) as browser:
        context = browser.new_context()
        sent = []

        def serve(route):
            sent.append(_names(route.request.all_headers().get("cookie", "")))
            route.fulfill(status=200, content_type="text/html", body="<!doctype html><title>c</title>")

        context.route(SITE + "**", serve)
        page = context.new_page()
        context.add_cookies(_cookies())
        first = context.cookies()
        for read_back in (False, True):
            if read_back:
                context.clear_cookies()
                context.add_cookies(first)
            page.goto(SITE)
            assert _names(page.evaluate("document.cookie")) == NAMES, read_back
            assert sent[-1] == NAMES, read_back
        assert {c["name"]: (c["sameSite"], c["secure"]) for c in context.cookies()} == {
            "absent": ("None", False), "lax": ("Lax", False), "none_secure": ("None", True), "none_plain": ("None", False)}

"""A retail Firefox on Windows knows three PlayReady key systems and refuses their configuration; every host must answer so.

A build without the Media Foundation CDM refused the three names themselves ("Key system is unsupported"), and a page
read the difference. The other PlayReady strings are unknown names on retail too (retail 159, win-2025 and win-arm).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

URL = "https://eme.test/"
CONFIGURATION = "Key system configuration is not supported"
UNKNOWN = "Key system is unsupported"
ANSWERS = {
    "com.microsoft.playready.recommendation": CONFIGURATION,
    "com.microsoft.playready.recommendation.3000": CONFIGURATION,
    "com.microsoft.playready.recommendation.3000.clearlead": CONFIGURATION,
    "com.microsoft.playready": UNKNOWN,
    "com.microsoft.playready.hardware": UNKNOWN,
    "com.microsoft.playready.software": UNKNOWN,
}
ASK = """async names => {
    const config = [{initDataTypes: ['cenc'], videoCapabilities: [{contentType: 'video/mp4; codecs="avc1.42E01E"'}]}];
    const answers = {};
    for (const name of names) {
        try {
            await navigator.requestMediaKeySystemAccess(name, config);
            answers[name] = 'granted';
        } catch (error) {
            answers[name] = error.message;
        }
    }
    return answers;
}"""


def test_the_playready_names_answer_like_windows(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        page = browser.new_page()
        page.route(URL, lambda route: route.fulfill(content_type="text/html", body="<!doctype html>"))
        page.goto(URL, timeout=30000)
        assert page.evaluate(ASK, list(ANSWERS)) == ANSWERS

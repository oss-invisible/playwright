"""``decodingInfo`` answers the same ``powerEfficient`` with a key system as without one.

With a software key system the engine asks a decoder about the clear stream, so the answer came from the
decoder of the host: a runner with no hardware decoder said ``false`` for 1080p H.264 where the declared
machine, and the same question without ``keySystemConfiguration``, say ``true``. Retail asks the decoder of
the one machine it runs on, both times. From ``firefox-78`` both answers are the declared one.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

# A secure context: the key system API does not exist on an insecure one.
URL = "https://media.test/"

READ = """async () => {
  const video = {contentType: 'video/mp4; codecs="avc1.640028"', width: 1920, height: 1080,
                 bitrate: 8000000, framerate: 30};
  const plain = await navigator.mediaCapabilities.decodingInfo({type: 'media-source', video});
  const keyed = await navigator.mediaCapabilities.decodingInfo({type: 'media-source', video,
    keySystemConfiguration: {keySystem: 'org.w3.clearkey', video: {robustness: ''}}});
  return {plain: [plain.supported, plain.powerEfficient],
          keyed: [keyed.supported, keyed.powerEfficient],
          access: keyed.keySystemAccess !== null};
}"""


def test_a_key_system_does_not_change_the_declared_power_efficiency(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US",
                             timezone="America/New_York") as browser:
        page = browser.new_page()
        page.route(URL, lambda route: route.fulfill(content_type="text/html", body="<title>media</title>"))
        page.goto(URL, timeout=60_000)
        got = page.evaluate(READ)

    assert got["plain"] == [True, True], got
    assert got["access"] and got["keyed"][0], got
    if engine_reaches("firefox-78"):
        assert got["keyed"] == got["plain"], got

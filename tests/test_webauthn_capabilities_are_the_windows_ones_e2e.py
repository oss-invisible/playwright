"""``PublicKeyCredential.getClientCapabilities()`` answers as retail Firefox for Windows, the same 17 keys and values on every host.

The four values that say what the build can use (``extension:largeBlob``, ``hybridTransport``, ``passkeyPlatformAuthenticator``,
``userVerifyingPlatformAuthenticator``) are constants of the Windows build; a Linux build read them false.

THE SOURCE OF THE EXPECTATION is retail Firefox 159.0 for Windows (``xul.dll`` sha256 fec21f3e..7e29), read on a Windows runner with no platform authenticator in two
launches with identical answers: ``data/webauthn_capabilities_retail_windows.json``.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

RECORD = Path(__file__).parent / "data" / "webauthn_capabilities_retail_windows.json"
PAGE = "/from-network"


def test_the_capabilities_are_the_ones_of_retail_windows(firefox_binary, fixture_server):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        read = page.evaluate("async () => Object.fromEntries(Object.entries(await PublicKeyCredential.getClientCapabilities()))")
    assert read == json.loads(RECORD.read_text(encoding="utf-8")), read

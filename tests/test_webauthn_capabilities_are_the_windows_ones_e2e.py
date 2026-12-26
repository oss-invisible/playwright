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


@pytest.mark.parametrize("declared", [True, False])
def test_the_platform_authenticator_is_the_one_the_seed_declares(declared, firefox_binary, fixture_server):
    """F447: retail asks webauthn.dll of the machine for ``isUserVerifyingPlatformAuthenticatorAvailable()``; here the declared
    machine answers, whatever the host has. ``isConditionalMediationAvailable()`` stays the constant of its pref
    (``PublicKeyCredential.cpp``) and the capabilities stay the ones of retail."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, pin={"hardware.platform_authenticator": declared}, binary_path=firefox_binary,
                             headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        read = page.evaluate(
            "async () => [await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable(),"
            " await PublicKeyCredential.isConditionalMediationAvailable(),"
            " Object.fromEntries(Object.entries(await PublicKeyCredential.getClientCapabilities()))]")
    assert read == [declared, True, json.loads(RECORD.read_text(encoding="utf-8"))], read


def test_the_platform_authenticator_takes_the_time_the_seed_declares(firefox_binary, fixture_server):
    """F447: retail waits for webauthn.dll, so the call takes a while, longer the first time of a session, and the calls
    after it do not all take the same time; here the engine waits as long as the persona declares: the first call
    ``uvpaa_first_ms``, the ones after it the times of the list ``uvpaa_ms`` in turn, from its start again after its end.
    The times are pinned far apart and far above what the call costs, so a missing wait, a first time given to every
    call, one time for all the later calls and a list read out of its order are all told. Known-bad: the answer in a few
    milliseconds, which no Windows Hello gives the first time."""
    from invisible_playwright import InvisiblePlaywright

    pin = {"hardware.platform_authenticator": True, "hardware.uvpaa_first_ms": 1500, "hardware.uvpaa_ms": [200, 1200]}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, locale="en-US",
                             timezone="America/New_York") as browser:
        context = browser.new_context()
        page = context.new_page()
        page.goto(fixture_server + PAGE, timeout=60_000)
        timed = ("async () => { const t = performance.now();"
                 " await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();"
                 " return performance.now() - t; }")
        first = page.evaluate(timed)
        later = [page.evaluate(timed) for _ in range(3)]
        other = context.new_page()
        other.goto(fixture_server + PAGE, timeout=60_000)
        later.append(other.evaluate(timed))
    # performance.now() is rounded to the millisecond: a few of them below the declared time are its rounding.
    assert first >= 1495, (first, later)
    bounds = [(195, 1100), (1195, 2200), (195, 1100), (1195, 2200)]
    assert all(low <= ms < high for (low, high), ms in zip(bounds, later, strict=True)), (first, later)

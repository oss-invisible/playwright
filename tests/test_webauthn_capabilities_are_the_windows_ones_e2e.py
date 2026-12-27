"""``PublicKeyCredential.getClientCapabilities()`` answers as retail Firefox for Windows, the same 17 keys and values on every host.

The four values that say what the build can use (``extension:largeBlob``, ``hybridTransport``, ``passkeyPlatformAuthenticator``,
``userVerifyingPlatformAuthenticator``) are constants of the Windows build; a Linux build read them false.

THE SOURCE OF THE EXPECTATION is retail Firefox 159.0 for Windows (``xul.dll`` sha256 fec21f3e..7e29), read on a Windows runner with no platform authenticator in two
launches with identical answers: ``data/webauthn_capabilities_retail_windows.json``.
"""
from __future__ import annotations

import itertools
import json
import os
import time
from pathlib import Path

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

RECORD = Path(__file__).parent / "data" / "webauthn_capabilities_retail_windows.json"
PAGE = "/from-network"
#: How long the parent process is stopped around an abort the page makes 1 s after its first request.
STOPPED_S = 5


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
    ``uvpaa_first_ms``, each one after it a time of the list ``uvpaa_ms`` drawn at random, as the order of the times of
    a real machine is chance. The times are pinned far apart and far above what the call costs, so a missing wait, a
    first time given to every call, one time for all the later calls and a list taken in turn are all told. Known-bad:
    the answer in a few milliseconds, which no Windows Hello gives the first time."""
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
        later = [page.evaluate(timed) for _ in range(22)]
        other = context.new_page()
        other.goto(fixture_server + PAGE, timeout=60_000)
        later += [other.evaluate(timed) for _ in range(2)]
    # performance.now() is rounded to the millisecond: a few of them below the declared time are its rounding.
    assert first >= 1495, (first, later)
    assert all(195 <= ms < 1100 or 1195 <= ms < 2200 for ms in later), (first, later)
    # Both times of the list, and not one after the other in turn: 24 draws leave either out by chance once in millions.
    slow = [ms >= 1100 for ms in later]
    assert True in slow and False in slow, (first, later)
    assert any(a == b for a, b in itertools.pairwise(slow)), (first, later)


# A request of the page, aborted after ``before`` ms and followed by a new one, ``times`` times; the outcome of the two requests of each
# time. ``sameTask``: the new request is made by the task that aborts. Otherwise it is made 50 ms after the parent process has read the
# cancel: with ``barrier`` a fetch of the page reaches the parent behind the cancel, on the same channel of the content process, and its
# answer says the cancel was read, however busy the parent is. In the same way the new request is given up as waiting only 1 s after
# the answer to a fetch made behind it, so the parent has read it.
ABORT_AND_ASK_AGAIN = """async ({kind, sameTask, times: count, before, barrier}) => {
    const bytes = () => crypto.getRandomValues(new Uint8Array(32));
    const request = (signal) => kind === "create"
        ? navigator.credentials.create({signal, publicKey: {
            rp: {name: "test", id: location.hostname}, user: {id: bytes(), name: "u", displayName: "u"},
            challenge: bytes(), pubKeyCredParams: [{type: "public-key", alg: -7}], timeout: 60000}})
        : navigator.credentials.get({signal, publicKey: {challenge: bytes(), rpId: location.hostname, timeout: 60000}});
    const outcome = (promise) => promise.then(() => "resolved", (error) => error.name);
    const after = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    const read = () => fetch(location.href, {cache: "no-store"});
    const times = [];
    for (let i = 0; i < count; i++) {
        const one = new AbortController();
        const first = outcome(request(one.signal));
        await after(before);
        const two = new AbortController();
        one.abort();
        if (!sameTask) {
            if (barrier) await read();
            await after(50);
        }
        const second = outcome(request(two.signal));
        times.push([await first, await Promise.race([second, read().then(() => after(1000)).then(() => "pending")])]);
        two.abort();
        await second;
        await after(100);
    }
    return times;
}"""


@pytest.mark.parametrize("same_task, second", [(True, "UnknownError"), (False, "pending")])
@pytest.mark.parametrize("kind", ["create", "get"])
def test_a_request_waits_as_in_a_session_with_a_window(kind, same_task, second, firefox_binary, fixture_server):
    """F451: a declared machine that cannot show the dialog of Windows Hello keeps ``create()`` and ``get()`` waiting for a
    person, as retail Firefox does with the dialog open, until the page aborts. In retail Firefox 162.0.2 for Windows, with a
    window, a request made by the task that aborts the one before ends in ``UnknownError``, the cancel of the one before being
    still under way, and one made 50 ms after the parent has read the cancel waits. Known-bad: a request of a headless
    session that ends by itself, or a second request of the same task that waits."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        # A relying party id is a name, never an address: the same server, by its name.
        page.goto(fixture_server.replace("127.0.0.1", "localhost") + PAGE, timeout=60_000)
        read = page.evaluate(ABORT_AND_ASK_AGAIN, {"kind": kind, "sameTask": same_task, "times": 5, "before": 200, "barrier": True})
    assert read == [["AbortError", second]] * 5, read


@pytest.mark.parametrize("barrier, second", [(True, "pending"), (False, "UnknownError")])
@pytest.mark.parametrize("kind", ["create", "get"])
def test_a_request_made_while_the_parent_is_stopped_waits_only_behind_the_fetch(kind, barrier, second, firefox_binary, fixture_server):
    """The case above with a parent process as busy as it can be: it is stopped from outside the browser while the page aborts
    and asks again. The 50 ms run in the content process, which is not stopped. With the fetch the new request leaves after the
    parent has read the cancel and waits. Without it the new request reaches the parent right behind the cancel and is answered
    as one of the same task: that is what says the parent was stopped. Known-bad: a case that reads a time of the page as a time
    the parent has had, which this stop answers with ``UnknownError``."""
    import psutil

    from _content_processes import engine_snapshot
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(fixture_server.replace("127.0.0.1", "localhost") + PAGE, timeout=60_000)
        parents = [psutil.Process(pid) for pid, (role, _, _) in engine_snapshot(os.getpid()).items() if role == "parent"]
        assert parents, "no parent process of the browser to stop"
        # The page has sent its first request by the time this returns, and aborts it 1 s later.
        page.evaluate("args => { window.asked = (" + ABORT_AND_ASK_AGAIN + ")(args); }",
                      {"kind": kind, "sameTask": False, "times": 1, "before": 1000, "barrier": barrier})
        for process in parents:
            process.suspend()
        try:
            time.sleep(STOPPED_S)
        finally:
            for process in parents:
                process.resume()
        read = page.evaluate("() => window.asked")
    assert read == [["AbortError", second]], read


def test_a_request_waits_when_the_platform_authenticator_was_asked_first(firefox_binary, fixture_server):
    """The two WebAuthn services are chosen once, when the service is created, and the first call of a session can be
    ``isUserVerifyingPlatformAuthenticatorAvailable()``, which the parent process answers on a background thread
    (``WebAuthnTransactionParent::RecvRequestIsUVPAA``). The ``create()`` made after it waits like any other. Known-bad: a
    service that gets its choice only when it is created on the main thread, so a page that asks this first has a
    ``create()`` that ends by itself in a headless session."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(fixture_server.replace("127.0.0.1", "localhost") + PAGE, timeout=60_000)
        page.evaluate("() => PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable()")
        read = page.evaluate(ABORT_AND_ASK_AGAIN, {"kind": "create", "sameTask": False, "times": 1, "before": 1000, "barrier": True})
    assert read == [["AbortError", "pending"]], read

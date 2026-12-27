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


# A request of the page, aborted and followed by a new one, ``times`` times. ``before``: the abort comes that many ms after the request, or,
# with "dialog", once the request has taken the focus from the page, as the dialog of retail does (F520). For each time the outcome of the two
# requests, and the ms the new one took to end (null while it waits). ``sameTask``: the new request is made by the task that aborts. Otherwise
# it is made 50 ms after the parent process has read the cancel: with ``barrier`` a fetch of the page reaches the parent behind the cancel, on
# the same channel of the content process, its answer says the cancel was read, however busy the parent is, and the page waits for its focus,
# without which the API refuses a request. In the same way the new request is given up as waiting only 1 s after the answer to a fetch made
# behind it, so the parent has read it.
ABORT_AND_ASK_AGAIN = """async ({kind, sameTask, times: count, before, barrier}) => {
    const bytes = () => crypto.getRandomValues(new Uint8Array(32));
    const request = (signal) => kind === "create"
        ? navigator.credentials.create({signal, publicKey: {
            rp: {name: "test", id: location.hostname}, user: {id: bytes(), name: "u", displayName: "u"},
            challenge: bytes(), pubKeyCredParams: [{type: "public-key", alg: -7}], timeout: 60000}})
        : navigator.credentials.get({signal, publicKey: {challenge: bytes(), rpId: location.hostname, timeout: 60000}});
    const outcome = (promise) => promise.then(() => "resolved", (error) => error.name);
    const after = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    const until = async (condition) => {
        const limit = performance.now() + 20000;
        while (!condition() && performance.now() < limit) await after(5);
    };
    const read = () => fetch(location.href, {cache: "no-store"});
    const times = [];
    for (let i = 0; i < count; i++) {
        const one = new AbortController();
        if (before === "dialog") await until(() => document.hasFocus());
        const first = outcome(request(one.signal));
        if (before === "dialog") await until(() => !document.hasFocus());
        else await after(before);
        const two = new AbortController();
        one.abort();
        if (!sameTask) {
            if (barrier) await read();
            await after(50);
            if (barrier) await until(() => document.hasFocus());
        }
        const asked = performance.now();
        const second = outcome(request(two.signal));
        let ms = null;
        second.then(() => { ms = Math.round(performance.now() - asked); });
        const end = await Promise.race([second, read().then(() => after(1000)).then(() => "pending")]);
        times.push([await first, end, ms]);
        two.abort();
        await second;
        await after(100);
    }
    return times;
}"""


@pytest.mark.parametrize("same_task, second", [(True, "NotAllowedError"), (False, "pending")])
@pytest.mark.parametrize("kind", ["create", "get"])
def test_a_request_waits_as_in_a_session_with_a_window(kind, same_task, second, firefox_binary, fixture_server):
    """F451: a declared machine that cannot show the dialog of Windows Hello keeps ``create()`` and ``get()`` waiting for a
    person, as retail Firefox does with the dialog open, until the page aborts. In retail Firefox 162.0.2 for Windows, with a
    window (probe run 52145413472), the dialog takes the focus from the page, so a request made by the task that aborts the
    one before ends in ``NotAllowedError`` (38 of 38 requests after the first of a session), and one made once the focus is
    back waits (F520). Known-bad: a request of a headless session that ends by itself, a page that keeps the focus while its
    request waits, or a second request of the same task that waits."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        # A relying party id is a name, never an address: the same server, by its name.
        page.goto(fixture_server.replace("127.0.0.1", "localhost") + PAGE, timeout=60_000)
        page.bring_to_front()
        read = page.evaluate(ABORT_AND_ASK_AGAIN, {"kind": kind, "sameTask": same_task, "times": 5, "before": "dialog", "barrier": True})
    assert [times[:2] for times in read] == [["AbortError", second]] * 5, read


@pytest.mark.parametrize("kind", ["create", "get"])
def test_an_abort_before_the_dialog_ends_the_next_request_after_the_time_retail_takes(kind, firefox_binary, fixture_server):
    """F520: aborted 20 ms after it, before the dialog is up, a request leaves the page its focus, and a new one made by the
    same task ends in ``UnknownError`` once the cancel is over. Retail Firefox 162.0.2 for Windows takes 99, 102 and 111 ms
    for the first request of a session on three machines, and 506 on a fourth whose dialog came up after the abort (probe
    run 52145413472); for the later ones a median of 3 ms, 60 at most (probe run 52150154884, 64 requests). Known-bad: the
    time of the first request given to every one."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(fixture_server.replace("127.0.0.1", "localhost") + PAGE, timeout=60_000)
        page.bring_to_front()
        read = page.evaluate(ABORT_AND_ASK_AGAIN, {"kind": kind, "sameTask": True, "times": 4, "before": 20, "barrier": True})
    assert [times[:2] for times in read] == [["AbortError", "UnknownError"]] * 4, read
    first, *later = [times[2] for times in read]
    # A timer of the parent never runs early by more than the rounding of performance.now(), and a busy runner only adds: the floor is
    # for the first request, and the ceiling, over the longest of retail and under the time of the first, for the median of the later ones.
    assert first >= 90, read
    assert sorted(later)[1] < 80, read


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
    assert [times[:2] for times in read] == [["AbortError", second]], read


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
    assert [times[:2] for times in read] == [["AbortError", "pending"]], read

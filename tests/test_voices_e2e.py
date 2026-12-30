"""`speechSynthesis.getVoices()` answers what retail Windows Firefox answers.

Measured on retail Windows Firefox 151 on 2026-10-13: David, Mark, Zira, then
David Desktop and Zira Desktop, all `en-US`, every one `localService` true and
none of them `default` (Gecko's SAPI backend never calls SetDefaultVoice).
Until invisible-core 44.39.0 the profile made David the default and listed Zira
before Mark. The list reaches the engine through `zoom.stealth.voices.list`,
so this reads it where a page reads it.

The session DECLARES the locale and the time zone that list belongs to. It
inherited them from the egress IP, so the test passed on US runners and failed
from anywhere else: from Italy the session was it-IT, and the list began with
Microsoft Cosimo, which is the right answer for that session and not the one
measured here ([B364]).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

RETAIL = [
    ["Microsoft David - English (United States)", "en-US", False, True],
    ["Microsoft Mark - English (United States)", "en-US", False, True],
    ["Microsoft Zira - English (United States)", "en-US", False, True],
    ["Microsoft David Desktop - English (United States)", "en-US", False, True],
    ["Microsoft Zira Desktop - English (United States)", "en-US", False, True],
]

READ = """() => new Promise(resolve => {
  const read = () => speechSynthesis.getVoices().map(
      v => [v.name, v.lang, v.default, v.localService]);
  const first = read().length;
  if (first) return resolve([first, read()]);
  speechSynthesis.addEventListener('voiceschanged', () => resolve([first, read()]),
                                   {once: true});
  setTimeout(() => resolve([first, read()]), 30000);
})"""


def test_the_voices_are_retail_windows_in_its_order_and_none_is_the_default(
        firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True,
                             locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto("about:blank")
        first, voices = page.evaluate(READ)
        # The first call in a content process that has not asked yet is empty in retail Firefox 159 (capture speech-voices/20261220, cases 2a and 2b: 0 voices, 6/6);
        # the list is there when `voiceschanged` comes.
        assert first == 0, first
        assert voices == RETAIL


# --- the voices of a Windows of each language (F557) -------------------------
# The list follows the Windows the session declares: the names, their `lang` and their order as SAPI gives them on a Windows with that interface language, read from
# Microsoft's images of Windows. zh-CN and zh-TW have commas in their names, which an engine before firefox-80 cut into pieces; nb-NO has a letter outside ASCII.

_ZIRA = ("Zira Desktop - English (United States)", "en-US")

BY_LANGUAGE = [
    ("de-DE", "Europe/Berlin", [
        ("Hedda - German (Germany)", "de-DE"),
        ("Katja - German (Germany)", "de-DE"),
        ("Stefan - German (Germany)", "de-DE"),
        ("Hedda Desktop - German", "de-DE"),
        _ZIRA]),
    ("zh-CN", "Asia/Shanghai", [
        ("Huihui - Chinese (Simplified, PRC)", "zh-CN"),
        ("Kangkang - Chinese (Simplified, PRC)", "zh-CN"),
        ("Yaoyao - Chinese (Simplified, PRC)", "zh-CN"),
        ("Huihui Desktop - Chinese (Simplified)", "zh-CN"),
        _ZIRA]),
    ("zh-TW", "Asia/Taipei", [
        ("Hanhan - Chinese (Traditional, Taiwan)", "zh-TW"),
        ("Tracy - Chinese (Traditional, Hong Kong S.A.R.)", "zh-HK"),
        ("Danny - Chinese (Traditional, Hong Kong S.A.R.)", "zh-HK"),
        ("Yating - Chinese (Traditional, Taiwan)", "zh-TW"),
        ("Zhiwei - Chinese (Traditional, Taiwan)", "zh-TW"),
        ("Hanhan Desktop - Chinese (Taiwan)", "zh-TW"),
        ("Tracy Desktop - Chinese(Traditional, HongKong SAR)", "zh-HK"),
        _ZIRA]),
    ("nb-NO", "Europe/Oslo", [
        ("Jon - Norwegian (Bokmål)", "nb-NO"),
        _ZIRA]),
]


@pytest.mark.parametrize("locale,timezone,voices", BY_LANGUAGE, ids=[row[0] for row in BY_LANGUAGE])
def test_the_voices_are_those_of_the_windows_of_the_session_language(
        firefox_binary, engine_at_least, locale, timezone, voices):
    engine_at_least("firefox-80")
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True,
                             locale=locale, timezone=timezone) as browser:
        page = browser.new_page()
        page.goto("about:blank")
        first, listed = page.evaluate(READ)
        assert first == 0, first
        assert listed == [["Microsoft " + name, lang, False, True] for name, lang in voices], listed


# --- voiceURI: the retail form, and what an empty declaration falls to ------
# Retail Windows Firefox's SAPI backend names a voice `urn:moz-tts:sapi:<name>?<lang>`;
# the engine's service in the main process builds that string from the declared list
# and puts the voices in Mozilla's registry. With an empty declaration (launched with the
# engine off, `zoom.stealth.fpp.hw_seed` 0: an active engine refuses an empty
# declaration) the service does not answer: Firefox's own path reads the host's
# registry (Windows) or speech-dispatcher (Linux).

READ_URIS = """() => speechSynthesis.getVoices().map(v => [v.name, v.voiceURI])"""

#: A voice no host has: the declaration, not a coincidence of the machine.
_ONLY = "Zaphod Quux - English (United States)"


def _uris(firefox_binary, extra_prefs):
    """The voices a page reads: asked until the list is not empty (the engine's
    answer is there at once; the host's comes when the host's service has loaded
    and may be empty, so the deadline is the end of the wait, not a failure)."""
    from _waits import wait_until
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True,
                             locale="en-US", timezone="America/New_York",
                             extra_prefs=extra_prefs) as browser:
        page = browser.new_page()
        page.goto("about:blank")

        def pump():
            page.wait_for_timeout(100)    # the events of a sync client are delivered while it calls the browser

        wait_until(lambda: page.evaluate(READ_URIS), 30, pump)
        return page.evaluate(READ_URIS)


#: The voices a page reads once an utterance at volume 0 has ended or failed: the request goes to the main process on the actor of the voices and the answer comes back after every
#: message about the voices that the main process had sent before it, so the list is the whole list.
READ_AFTER_A_ROUND_TRIP = """() => new Promise(resolve => {
  const synth = window.speechSynthesis;
  const list = () => synth.getVoices().map(v => [v.name, v.voiceURI]);
  synth.getVoices();
  const u = new SpeechSynthesisUtterance('x');
  u.volume = 0;
  u.onend = u.onerror = () => resolve(list());
  synth.speak(u);
})"""


def _after_a_round_trip(firefox_binary, extra_prefs):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True,
                             locale="en-US", timezone="America/New_York",
                             extra_prefs=extra_prefs) as browser:
        page = browser.new_page()
        page.goto("about:blank")
        return page.evaluate(READ_AFTER_A_ROUND_TRIP)


def test_the_voice_uri_is_the_retail_form_and_an_empty_list_falls_to_the_registry(
        firefox_binary):
    declared = _uris(firefox_binary, None)
    assert declared == [[name, "urn:moz-tts:sapi:%s?en-US" % name] for name, *_ in RETAIL], declared
    assert not any(uri.startswith("stealth") for _n, uri in declared), declared

    # The declaration is what answers: a one-voice list is the whole answer.
    one = _uris(firefox_binary, {"zoom.stealth.voices.list": "%s|en-US|0|1" % _ONLY})
    assert one == [[_ONLY, "urn:moz-tts:sapi:%s?en-US" % _ONLY]], one

    # Negative control: the same launch with an EMPTY declaration. An active engine refuses to start with one (the declaration gate, gfx/thebes/StealthDeclarationGate.cpp,
    # `zoom.stealth.voices.list` in its list of strings), so the empty list is launched with the engine off (`zoom.stealth.fpp.hw_seed` 0), which is Firefox stock: the service of
    # the engine puts nothing in the registry and the page reads what the host's registry (Windows) or speech-dispatcher (Linux) lists. Whatever that is, it is not the declared
    # voice of the launch above, and no URI is of the engine's internal `stealth` form. The list is read after a round trip to the main process on the channel of the voices (an
    # utterance at volume 0 that ends or fails), because a host with no voices never says "empty" by an event, and a list read before the answer could be a list read too soon.
    empty = _after_a_round_trip(firefox_binary, {"zoom.stealth.fpp.hw_seed": 0, "zoom.stealth.voices.list": ""})
    assert all(name != _ONLY for name, _uri in empty), empty
    assert not any(uri.startswith("stealth") for _n, uri in empty), empty
    assert empty != one, (empty, one)

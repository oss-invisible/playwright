"""A change of the languages in the persona file is ONE ``languagechange`` in the window and ONE in a dedicated worker, as a change of ``intl.accept_languages``
is in retail Firefox: the list a handler reads is already the new one, a file saved again with the same languages is no event, and two changes are two events.

Each test has its own browser. The page registers a ``languagechange`` listener on ``window`` and starts a dedicated worker BEFORE any change; the worker has
its own listener on ``self`` and reports to the page, with ``postMessage``, the list it reads inside its handler. Each handler records the list and the
language it reads at the moment it runs. The marker that a change of the file was applied is the reading it moves (the list, or the zone the page reads); the
last step of a test is a change of the zone alone, after which the counts are read again: the watcher looks at the file in order, so whatever the earlier
saves made has been heard by then.
"""
from __future__ import annotations

import pytest

from _persona_live import DEADLINE_S, edit, launched_values, other_than_born, resave_with_other_bytes, serving
from _waits import wait_until

pytestmark = pytest.mark.e2e

SEED = 43

# Candidates: a launch with no ``timezone=`` takes its zone from the exit it measures and its list from the session, so neither is known in advance; the
# session fixture picks from these the lists and the zone that differ from the ones the launch wrote (``_persona_live.other_than_born``).
LISTS = (("it-IT", "it", "en-US", "en"), ("fr-FR", "fr", "en-US", "en"), ("es-ES", "es", "en-US", "en"))
ZONES = ("Asia/Tokyo", "Pacific/Auckland", "America/Chicago", "America/New_York")

PAGE = b"""<!doctype html><title>languages</title>
<script>
window.__window_events = [];
window.__worker_events = [];
window.__worker_ready = false;
window.addEventListener('languagechange', () => {
  window.__window_events.push({languages: Array.from(navigator.languages), language: navigator.language});
});
window.__worker = new Worker('/language-worker.js');
window.__worker.onmessage = event => {
  if (event.data.type === 'ready') window.__worker_ready = true;
  else window.__worker_events.push({languages: event.data.languages, language: event.data.language, locale: event.data.locale});
};
</script>"""

WORKER = b"""
self.addEventListener('languagechange', () => {
  postMessage({type: 'languagechange', languages: Array.from(navigator.languages), language: navigator.language,
               locale: Intl.DateTimeFormat().resolvedOptions().locale});
});
postMessage({type: 'ready'});
"""

LOOK = """() => ({window: window.__window_events, worker: window.__worker_events, zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
                languages: Array.from(navigator.languages)})"""


class _Session:
    """A browser with a page whose window and dedicated worker (born before any change) record what they read inside each ``languagechange``."""

    def __init__(self, page, profile):
        self.page = page
        self.profile = profile
        self.seen = {}
        born = launched_values(profile)
        self.first = other_than_born("list of languages", born.languages, LISTS)
        self.second = other_than_born("list of languages", born.languages, LISTS, apart=(self.first,))
        self.zone = other_than_born("zone", born.timezone, ZONES)

    def pump(self):
        self.page.wait_for_timeout(50)       # lets the events of the client be read; the deadline of each wait is the only clock

    def look(self):
        self.seen = self.page.evaluate(LOOK)
        return self.seen

    def wait(self, condition, what):
        assert wait_until(lambda: condition(self.look()), DEADLINE_S, self.pump), "%s: last read %r" % (what, self.seen)

    def counts(self):
        seen = self.look()
        return len(seen["window"]), len(seen["worker"])

    def change_the_zone_alone(self, zone):
        """The barrier: a change that moves no language, read from the zone the page reads. The earlier saves of the file have been looked at by then."""
        edit(self.profile, timezone=zone)
        self.wait(lambda seen: seen["zone"] == zone, "the page did not read the zone %s of the file" % zone)


@pytest.fixture
def session(firefox_binary, tmp_path):
    from invisible_playwright import InvisiblePlaywright
    profile = tmp_path / "profile"
    routes = {"/": ("text/html", PAGE), "/language-worker.js": ("application/javascript", WORKER)}
    with serving(routes) as base, InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                                     profile_dir=profile) as context:
        page = context.new_page()
        page.goto(base + "/", timeout=30_000)
        run = _Session(page, profile)
        run.wait(lambda seen: page.evaluate("() => window.__worker_ready"), "the dedicated worker did not start")
        assert run.look()["window"] == [] and run.seen["worker"] == [] and run.seen["languages"] == list(launched_values(profile).languages)
        yield run


def test_a_window_hears_one_languagechange_and_reads_the_new_list_in_the_same_handler(session):
    """Retail: the list of ``navigator.languages`` is the new one when ``languagechange`` runs, and the event comes once."""
    edit(session.profile, languages=session.first)
    session.wait(lambda seen: len(seen["window"]) >= 1, "the window heard no languagechange after the file named a new list")
    expected = {"languages": list(session.first), "language": session.first[0]}
    assert session.seen["window"] == [expected], "the handler of the window read %r, the file says %r" % (session.seen["window"], expected)
    session.change_the_zone_alone(session.zone)
    assert session.seen["window"] == [expected], "an event came after the list was settled: %r" % (session.seen["window"],)


def test_a_dedicated_worker_hears_one_languagechange_and_reads_the_new_list(session):
    """Retail: a dedicated worker is told when ``intl.accept_languages`` changes; its ``navigator.languages`` is the new list inside the handler, once,
    and its ``Intl`` locale is the new first language."""
    edit(session.profile, languages=session.first)
    session.wait(lambda seen: len(seen["worker"]) >= 1, "the dedicated worker heard no languagechange after the file named a new list")
    # the worker's Intl takes the first tag of the new list, as its navigator.language does
    expected = {"languages": list(session.first), "language": session.first[0], "locale": session.first[0]}
    assert session.seen["worker"] == [expected], "the handler of the worker read %r, the file says %r" % (session.seen["worker"], expected)
    session.change_the_zone_alone(session.zone)
    assert session.seen["worker"] == [expected], "an event came after the list was settled: %r" % (session.seen["worker"],)


def test_no_event_in_the_window_or_the_worker_when_the_resolved_list_does_not_change(session):
    """The file saved again with the same values and other bytes changes its digest and no language: retail has no change of ``intl.accept_languages`` then."""
    resave_with_other_bytes(session.profile)
    session.change_the_zone_alone(session.zone)         # the watcher reads in order: the save above has been looked at once the zone is read
    assert session.counts() == (0, 0), "a file saved again with the same languages made an event: %r" % (session.seen,)
    assert session.seen["languages"] == list(launched_values(session.profile).languages) and session.seen["window"] == [] and session.seen["worker"] == []


def test_two_changes_in_a_row_are_two_events_not_one_and_not_three(session):
    """Retail: each change of the list is one ``languagechange`` in the window and one in the worker."""
    edit(session.profile, languages=session.first)
    session.wait(lambda seen: seen["languages"] == list(session.first) and len(seen["window"]) >= 1 and len(seen["worker"]) >= 1,
                 "the window and the worker did not both hear the first list")
    edit(session.profile, languages=session.second)
    session.wait(lambda seen: seen["languages"] == list(session.second) and len(seen["window"]) >= 2 and len(seen["worker"]) >= 2,
                 "the window and the worker did not both hear the second list")
    session.change_the_zone_alone(session.zone)
    expected = [{"languages": list(session.first), "language": session.first[0]}, {"languages": list(session.second), "language": session.second[0]}]
    assert session.seen["window"] == expected, "the window heard %r, expected one event for each list: %r" % (session.seen["window"], expected)
    expected = [dict(event, locale=event["language"]) for event in expected]
    assert session.seen["worker"] == expected, "the worker heard %r, expected one event for each list: %r" % (session.seen["worker"], expected)

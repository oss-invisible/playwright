"""A page that keeps the constructors of a frame it removed, or of a popup it closed, reads the same zone and the same language from them as from its own
after a change of the persona file.

Retail Firefox has one zone and one default locale in a content process: the realm of a removed frame or of a closed popup follows a change of the system's
zone like every other realm, so ``new w.Date(0).getTimezoneOffset()`` there equals the page's own. A browser that gives each realm its own zone has to give
the change to the realms that left the tree too, or the page reads two zones at once. ``document.lastModified`` of the same documents says the zone as well
(a document with no ``Last-Modified`` header formats the time of the reading), and ``navigator.languages`` of the other realm says the language list.
It is read there only after the change: a navigator that was never read holds no list from before.

Two contexts of one browser are two containers: a change of the file moves the one that follows the file and leaves the realms of a context with a zone
and a locale of its own as they are.
"""
from __future__ import annotations

import glob
import os
import tempfile
from pathlib import Path

import pytest
from invisible_core.juggler._profile import PROFILE_PREFIX

from _persona_live import DEADLINE_S, edit, launched_values, other_than_born, serving
from _waits import GESTURE_NEVER_EXPIRES, wait_until

pytestmark = pytest.mark.e2e

SEED = 43

# No candidate shares its offset at the epoch with another; the premise below checks that the page's own offset moves with the change.
ZONES = ("Asia/Kolkata", "Asia/Tokyo", "Australia/Adelaide")
LISTS = (("it-IT", "it", "en-US", "en"), ("fr-FR", "fr", "en-US", "en"), ("es-ES", "es", "en-US", "en"))

PAGE = b"""<!doctype html><title>detached realms</title>
<button id="open" onclick="window.__popup = window.open('/child')">open</button>
<script>
window.__keep = w => ({Date: w.Date, Intl: w.Intl, document: w.document, navigator: w.navigator});
</script>"""

CHILD = b"<!doctype html><title>child</title><p>child</p>"

# The same readings from the page and from the constructors kept of the other realm, in one task, so the two clocks are the same instant.
LOOK = """withLanguages => {
  const read = (D, I, d) => ({
    offset: new D(0).getTimezoneOffset(),
    zone: new I.DateTimeFormat().resolvedOptions().timeZone,
    locale: new I.DateTimeFormat().resolvedOptions().locale,
    modified: D.parse(d.lastModified.replace(/^(\\d+)\\/(\\d+)\\/(\\d+) /, '$3/$1/$2 ')),
  });
  const own = read(Date, Intl, document);
  const kept = window.__kept;
  const other = read(kept.Date, kept.Intl, kept.document);
  // lastModified is a wall clock: both are parsed by the page's own parser, so equal zones give the same number to the second or two.
  other.modified = read(Date, Intl, kept.document).modified;
  if (withLanguages) {
    own.languages = [...navigator.languages];
    other.languages = [...kept.navigator.languages];
  }
  return {own, other};
}"""


def _detach_a_frame(page):
    page.evaluate("""async () => {
      const frame = document.createElement('iframe');
      frame.src = '/child';
      await new Promise(done => { frame.onload = done; document.body.appendChild(frame); });
      window.__kept = window.__keep(frame.contentWindow);
      frame.remove();
    }""")


def _close_a_popup(page):
    with page.expect_popup() as opened:
        page.click("#open")
    opened.value.wait_for_load_state("load")
    page.evaluate("() => { window.__kept = window.__keep(window.__popup); }")
    with opened.value.expect_event("close"):
        page.evaluate("() => window.__popup.close()")


@pytest.mark.parametrize("leave", [_detach_a_frame, _close_a_popup], ids=["removed_frame", "closed_popup"])
def test_the_realm_that_left_the_tree_reads_the_zone_and_the_language_of_the_page_after_a_change_of_the_file(firefox_binary, tmp_path, leave):
    from invisible_playwright import InvisiblePlaywright
    profile = tmp_path / "profile"
    routes = {"/": ("text/html", PAGE), "/child": ("text/html", CHILD)}
    with serving(routes) as base, InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                                     profile_dir=profile, extra_prefs=GESTURE_NEVER_EXPIRES) as context:
        page = context.new_page()
        page.goto(base + "/", timeout=30_000)
        leave(page)
        born = launched_values(profile)
        zone = other_than_born("zone", born.timezone, ZONES)
        languages = other_than_born("list of languages", born.languages, LISTS)
        before = page.evaluate(LOOK, False)
        assert before["other"]["offset"] == before["own"]["offset"] and before["other"]["locale"] == before["own"]["locale"], before

        edit(profile, timezone=zone, languages=languages)
        seen = {}

        def changed():
            seen.update(page.evaluate(LOOK, False))
            return seen["own"]["zone"] == zone and seen["own"]["locale"] == languages[0]

        assert wait_until(changed, DEADLINE_S, lambda: page.wait_for_timeout(50)), "the page did not read the new zone and language: %r" % (seen,)
        seen = page.evaluate(LOOK, True)
        own, other = seen["own"], seen["other"]
        assert own["offset"] != before["own"]["offset"], "the premise: the offset of the page moved with the zone, %r then %r" % (before, seen)
        assert (other["offset"], other["zone"], other["locale"]) == (own["offset"], own["zone"], own["locale"]), (
            "the realm that left the tree reads %r, the page reads %r" % (other, own))
        assert abs(other["modified"] - own["modified"]) < 60_000, "lastModified of the two documents: %r and %r" % (other, own)
        assert own["languages"] == list(languages), "the premise: the page reads the new list, %r" % (own,)
        assert other["languages"] == own["languages"], "navigator.languages: the realm that left the tree reads %r, the page reads %r" % (other, own)


def _profile_folders():
    """The profile folders this process's launches have made (``<prefix><pid>_<random>`` in the temporary folder)."""
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "%s%d_*" % (PROFILE_PREFIX, os.getpid()))))


@pytest.mark.parametrize("leave", [_detach_a_frame, _close_a_popup], ids=["removed_frame", "closed_popup"])
def test_a_change_of_the_file_leaves_the_realms_of_another_container_with_its_own_values_as_they_are(firefox_binary, leave):
    from invisible_playwright import InvisiblePlaywright
    routes = {"/": ("text/html", PAGE), "/child": ("text/html", CHILD)}
    existing = _profile_folders()
    with serving(routes) as base, InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                                     extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        made = _profile_folders() - existing
        assert len(made) == 1, "the launch made %d profile folders: %r" % (len(made), sorted(made))
        profile = Path(made.pop())
        following = browser.new_context().new_page()
        fixed = browser.new_context(timezone_id="Africa/Cairo", locale="de-DE").new_page()
        for page in (following, fixed):
            page.goto(base + "/", timeout=30_000)
            leave(page)
        born = launched_values(profile)
        zone = other_than_born("zone", born.timezone, ZONES)
        languages = other_than_born("list of languages", born.languages, LISTS)
        before = fixed.evaluate(LOOK, False)

        edit(profile, timezone=zone, languages=languages)
        seen = {}

        def changed():
            seen.update(following.evaluate(LOOK, False))
            return seen["own"]["zone"] == zone and seen["own"]["locale"] == languages[0]

        assert wait_until(changed, DEADLINE_S, lambda: following.wait_for_timeout(50)), "the context that follows the file did not change: %r" % (seen,)
        seen = fixed.evaluate(LOOK, True)
        for realm in ("own", "other"):
            read = seen[realm]
            assert (read["offset"], read["zone"], read["locale"]) == (before[realm]["offset"], "Africa/Cairo", "de-DE"), (
                "the %s realm of the context with values of its own moved with the other container: %r then %r" % (realm, before, seen))
        assert seen["other"]["languages"] == seen["own"]["languages"] and seen["own"]["languages"][0] == "de-DE", seen

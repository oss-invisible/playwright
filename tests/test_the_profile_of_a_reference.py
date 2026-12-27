"""What the profile of a reference holds: every notice the core keeps off the page of ours is off for it too, and a launch with Marionette takes it.

That every launch of a reference takes this profile is read from the sources by ``test_a_reference_firefox_has_seen_the_notices.py``.
"""
from __future__ import annotations

import _marionette
import _reference_profile
from invisible_core.prefs import product


def test_every_bar_the_core_keeps_off_the_page_is_off_for_a_reference():
    """A notice the core declares off for ours and a reference still has is a bar over one page and not over the other."""
    declared = {pref.name for pref in product.BASELINE if getattr(pref, "source", None) in (product._IN_USE, product._NOTICE)}
    assert declared and declared <= set(_reference_profile.NOTICE_PREFS), sorted(declared - set(_reference_profile.NOTICE_PREFS))


def test_a_launch_with_marionette_of_a_reference_has_seen_the_notices(tmp_path):
    seen = _reference_profile.prefs()
    assert seen and seen.items() <= _marionette.stock_launch()["firefox_user_prefs"].items()
    _marionette.command("firefox", tmp_path, {})
    written = (tmp_path / "user.js").read_text(encoding="utf-8")
    assert all('user_pref("%s", ' % name in written for name in seen)
    # Not ours: the core declares them for ours, and a test reads that on the browser.
    assert not set(seen) & set(_marionette.launch()["extra_prefs"])

"""The profile of a reference (retail, or Playwright's own Firefox) is that of a person who has already seen Mozilla's notices, as the profile the core declares for
ours is (``invisible_core/prefs/product.py``).

Without it the reference gets a bar above the page and every number read in the window moves with it: the updated privacy notice from the live Remote Settings, and,
on the second launch of a profile (which a retail reference is), the offer to restore the session of before (``SessionWindowUI.maybeShowRestoreSessionInfoBar``).
Every launch of a reference takes these prefs from here: ``_marionette.command`` and ``_marionette.stock_launch`` for a launch with Marionette,
``firefox_user_prefs=_reference_profile.prefs(...)`` for the others. ``tests/test_a_reference_firefox_has_seen_the_notices.py`` is red for a launch that does not.
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

#: The names the core declares; their values are read from it, never written here.
NOTICE_PREFS = (
    "termsofuse.acceptedVersion", "termsofuse.acceptedDate", "termsofuse.firstAcceptedDate",
    "browser.startup.couldRestoreSession.count", "security.sandbox.warn_unprivileged_namespaces",
)


def prefs(extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The user prefs of a launch of a reference: the notices seen, and ``extra`` on top."""
    from invisible_core.prefs import _BASELINE

    return {**{name: _BASELINE[name] for name in NOTICE_PREFS}, **(extra or {})}

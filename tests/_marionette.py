"""The one place a launch that starts Marionette is born: ours, stock Playwright's Firefox and a Firefox started by hand (retail).

At the start of the command line (``Marionette.sys.mjs:181``, after ``user.js`` is read) Marionette applies its recommended prefs on the default branch unless
``remote.prefs.recommended`` is false (``RecommendedPreferences.sys.mjs:527``): among them the focus test mode, the connectivity and captive portal services
off, Safe Browsing and telemetry off, the popup blocker off, the feeds of the new tab and the thumbnails off. A browser measured under them is not the product,
and it is not the Firefox of a user. So every launch with Marionette is born here, with ``remote.prefs.recommended`` false and a free Marionette port.

The arguments are private on purpose: a launch takes them together with its prefs (``launch``, ``stock_launch``, ``command``), never alone.
``tests/test_a_launch_with_marionette_is_born_in_one_place.py`` is red for a launch that writes them by hand.

A script of the chrome needs system access, which this Firefox reads from the environment of the browser only (``RemoteAgent.sys.mjs:28``,
``MOZ_REMOTE_ALLOW_SYSTEM_ACCESS``; the argument of ``_ARGS`` is not read). Importing this module sets it: the browser of ours takes the environment of the test
process, and a stock launch takes a copy of it that can be made before ``stock_launch`` is called.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

import _reference_profile

_ARGS = ("-marionette", "-remote-allow-system-access")
os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
#: What every launch with Marionette holds.
PREFS = {"remote.prefs.recommended": False}


def prefs(extra: Optional[Mapping[str, Any]] = None, *, recommended: bool = False) -> Dict[str, Any]:
    """The user prefs of a launch with Marionette: ``extra``, a free port, and none of the recommended prefs of Marionette (whatever ``extra`` says).
    ``recommended`` True keeps them: only the twins of retail of the oracle lab do (``_dualstack_cells.CellRetailSession(marionette_recommended=True)``)."""
    out = dict(extra or {})
    out["marionette.port"] = 0
    if not recommended:
        out.update(PREFS)
    return out


def launch(extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The keywords of a launch of ours (``launch_case``, ``InvisiblePlaywright``): ``**launch(extra_prefs)``."""
    return {"extra_args": list(_ARGS), "extra_prefs": prefs(extra)}


def stock_launch(extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The keywords of ``firefox.launch`` of a Playwright client, a reference."""
    return {"args": list(_ARGS), "firefox_user_prefs": prefs(_reference_profile.prefs(extra))}


def command(executable: str, profile: Any, user_prefs: Mapping[str, Any], *before_url: str, recommended: bool = False) -> List[str]:
    """Writes ``user.js`` into ``profile`` and returns the command line of a Firefox started by hand with Marionette (a reference), on ``about:blank``."""
    written = sorted(prefs(_reference_profile.prefs(user_prefs), recommended=recommended).items())
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in written), encoding="utf-8")
    return [executable, "-no-remote", "-profile", str(profile), *_ARGS, *before_url, "about:blank"]

"""#799 study: `-p plugin_probe`, after plugin_ours: every launch of the suite runs the instrumented browser of this arm."""
import os

import ours


def _session(headless, args, prefs):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(ours.SEED, headless=headless, timezone=ours.TIMEZONE, locale=ours.LOCALE,
                               extra_args=list(args) if args else None, extra_prefs=dict(prefs) if prefs else None, humanize=False,
                               binary_path=os.environ["INVPW_BINARY_PATH"])


ours._session = _session

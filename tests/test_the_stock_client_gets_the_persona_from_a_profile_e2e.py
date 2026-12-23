"""Stock Playwright (the version the official suite runs) on our binary: preferences go in the profile, never in the protocol.

The engine refuses ``firefox_user_prefs``, because a preference has to be there before the browser starts. The recipe the docs give is the core's direct
launch plan (``build_launch_plan``: it writes ``user.js`` into the profile and returns the environment) and ``launch_persistent_context`` on that profile.
The page of that browser reads what the page of the wrapper reads for the same seed, zone and language.
"""
from __future__ import annotations

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import OwnDisplay, stock_client
from invisible_core import build_launch_plan, get_default_stealth_prefs

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

SEED = 42
ZONE = "Asia/Tokyo"
LANGUAGE = "ja-JP"

REFUSAL = ("Browser.enable no longer applies preferences. They are written into the profile before startup, so a browser started this way already "
           "has them. Remove userPrefs from the request.")

READ = """() => {
  const gl = document.createElement('canvas').getContext('webgl');
  const debug = gl && gl.getExtension('WEBGL_debug_renderer_info');
  return {
    screen: [screen.width, screen.height, devicePixelRatio],
    zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    language: navigator.language,
    cores: navigator.hardwareConcurrency,
    gpu: gl ? [gl.getParameter(debug.UNMASKED_VENDOR_WEBGL), gl.getParameter(debug.UNMASKED_RENDERER_WEBGL)] : null,
  };
}"""


def test_firefox_user_prefs_of_the_stock_client_is_refused(firefox_binary):
    prefs = get_default_stealth_prefs(SEED, timezone=ZONE, locale=LANGUAGE)

    def run() -> str:
        with stock_client()() as p, OwnDisplay() as display:
            with pytest.raises(Exception) as refused:
                p.firefox.launch(executable_path=firefox_binary, headless=False, firefox_user_prefs=prefs, env=display.environ())
            return str(refused.value)

    assert REFUSAL in in_a_thread_of_its_own(run)


def test_a_profile_written_by_the_core_gives_the_stock_client_the_persona(firefox_binary, tmp_path):
    with InvisiblePlaywright(seed=SEED, timezone=ZONE, locale=LANGUAGE, binary_path=firefox_binary, headless=True) as browser:
        ours = browser.new_page().evaluate(READ)

    plan = build_launch_plan(SEED, profile_dir=tmp_path / "profile", binary_path=firefox_binary, timezone=ZONE, locale=LANGUAGE)

    def run() -> dict:
        with stock_client()() as p, OwnDisplay() as display:
            context = p.firefox.launch_persistent_context(str(plan.profile_dir), executable_path=plan.binary, headless=False, no_viewport=True,
                                                          env=display.environ(plan.env))
            try:
                return context.new_page().evaluate(READ)
            finally:
                context.close()

    stock = in_a_thread_of_its_own(run)

    assert ours["zone"] == ZONE and ours["language"] == LANGUAGE and ours["gpu"], ours
    assert stock == ours

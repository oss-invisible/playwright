"""A page reads the machine the seed's profile describes, and that machine is one Windows can be.

invisible-core #419: a seed could draw a machine no Windows user has. The core's unit tests hold the invariants on the
prefs of the profile (``tests/test_no_seed_gives_an_impossible_value.py``); what they cannot see is that the page of a
real engine reads those values, and not another GPU, thread count, screen or scale that would break the story again.
One seed of each GPU vendor; the known-bad is a launch whose page reads a value of the host instead of the declared one.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

_READ = """() => {
  const gl = document.createElement('canvas').getContext('webgl');
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  return {
    vendor: gl.getParameter(info.UNMASKED_VENDOR_WEBGL), renderer: gl.getParameter(info.UNMASKED_RENDERER_WEBGL),
    threads: navigator.hardwareConcurrency, width: screen.width, height: screen.height,
    availWidth: screen.availWidth, availHeight: screen.availHeight, dpr: devicePixelRatio,
  };
}"""


@pytest.mark.parametrize("vendor", ["NVIDIA", "AMD", "Intel"])
def test_the_page_reads_a_machine_windows_can_be(firefox_binary, vendor):
    from invisible_core import generate_profile
    from invisible_playwright import InvisiblePlaywright

    seed = next(s for s in range(1000) if generate_profile(s).gpu.vendor == f"Google Inc. ({vendor})")
    profile = generate_profile(seed)
    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, seed=seed) as browser:
        read = browser.new_page().evaluate(_READ)

    assert read["vendor"] == f"Google Inc. ({vendor})"
    assert read["renderer"].startswith(f"ANGLE ({vendor}, "), read["renderer"]
    assert not any(word in read["renderer"] for word in ("Basic Render", "llvmpipe", "softpipe", "SwiftShader"))
    assert read["threads"] == profile.hardware.concurrency and read["threads"] % 2 == 0 and read["threads"] >= 2
    screen = profile.screen
    assert [read["width"], read["height"], read["availWidth"], read["availHeight"]] == [
        screen.width, screen.height, screen.avail_width, screen.avail_height]
    # Firefox's scale is a whole number of app units a device pixel (60 to the CSS pixel).
    assert read["dpr"] == pytest.approx(60 / round(60 / screen.dpr))

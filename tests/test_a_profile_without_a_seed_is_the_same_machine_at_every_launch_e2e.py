"""A persistent profile opened without a seed is the same machine at every launch.

Until invisible-playwright 0.36.0 every launch drew a new seed, so a site saw the cookies of a profile on another GPU,
screen and font list each time. The page reads what a site would: the unmasked WebGL renderer, the screen, the device
pixel ratio, the cores and which fonts of a fixed list change the width of a text.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.e2e

_MACHINE = """() => {
  const gl = document.createElement('canvas').getContext('webgl');
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  const ctx = document.createElement('canvas').getContext('2d');
  const width = font => { ctx.font = `48px ${font}`; return ctx.measureText('mmmmmmmmmmlli0Oq').width; };
  const names = ['Arial', 'Bahnschrift', 'Calibri', 'Candara', 'Century Gothic', 'Consolas', 'Ebrima', 'Gabriola',
                 'Leelawadee UI', 'MS Reference Sans Serif', 'Segoe UI Variable', 'Sitka', 'Sylfaen'];
  return {
    renderer: gl.getParameter(info.UNMASKED_RENDERER_WEBGL),
    screen: [screen.width, screen.height, screen.availWidth, screen.availHeight, devicePixelRatio],
    cores: navigator.hardwareConcurrency,
    fonts: names.filter(n => width(`"${n}", monospace`) !== width('monospace')),
  };
}"""


def _machine(firefox_binary, profile, **seed):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, profile_dir=profile, **seed) as browser:
        return browser.new_page().evaluate(_MACHINE)


def _another_machine(seed):
    """The first seed after ``seed`` whose GPU and screen both differ from it, by what the public profile says."""
    from invisible_core import generate_profile

    def of(s):
        profile = generate_profile(s)
        return profile.gpu.renderer, profile.screen.width

    return next(s for s in range(seed + 1, seed + 500) if all(a != b for a, b in zip(of(s), of(seed))))


def test_two_launches_of_a_profile_without_a_seed_are_the_same_machine(firefox_binary, tmp_path):
    profile = tmp_path / "kept"
    first = _machine(firefox_binary, profile)
    assert _machine(firefox_binary, profile) == first
    assert _machine(firefox_binary, profile) == first


def test_the_page_tells_the_machines_of_two_seeds_apart(firefox_binary, tmp_path):
    """The control of the test above: what the page reads differs between two seeds, so an equality above says something."""
    one = _machine(firefox_binary, tmp_path / "one", seed=1)
    other = _machine(firefox_binary, tmp_path / "other", seed=_another_machine(1))
    assert one != other

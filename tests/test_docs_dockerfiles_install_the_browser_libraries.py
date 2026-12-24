"""Every image in the docs that starts from a bare Debian installs what the browser needs.

On Linux the browser loads GTK and ALSA from the system and starts its own Xvfb, and a
slim image has none of the three. Seven pages shipped `python:3.1x-slim` images without
them, and the launch failed for anyone who copied one. An image that starts from
Playwright's own image gets them from there and is not read here.

Debian 13 renamed the two libraries with a `t64` suffix; Debian 12 does not have
those names, so `apt-get install` fails on a wrong suffix in either direction.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FENCE = re.compile(r"^```dockerfile\n(.*?)^```", re.S | re.M)
BARE = re.compile(r"^FROM (?:--platform=\S+ )?((?:python:[\d.]+-slim|debian:)\S*)", re.M)


def bare_images():
    for page in [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]:
        for fence in FENCE.findall(page.read_text(encoding="utf-8")):
            base = BARE.search(fence)
            if base:
                yield page.name, base.group(1), fence


def test_every_bare_debian_image_installs_xvfb_gtk_and_alsa():
    images = list(bare_images())
    assert images, "no image read: the fences or the base names changed"
    wrong = []
    for page, base, fence in images:
        suffix = "" if "bookworm" in base else "t64"
        words = set(fence.replace("\\", " ").split())
        for package in ("xvfb", "libgtk-3-0" + suffix, "libasound2" + suffix):
            if package not in words:
                wrong.append(f"{page} ({base}) does not install {package}")
    assert not wrong, "\n".join(wrong)

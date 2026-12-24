"""A test that runs the retail reference beside ours: the port asked without a profile is ours, not the one of the browser started first."""
from pathlib import Path

import psutil

import webfont_probe


class _Engine:
    def __init__(self, profile: Path, port: int):
        self.profile = profile
        profile.mkdir()
        (profile / "MarionetteActivePort").write_text("%d\n" % port, encoding="utf-8")

    def exe(self):
        return "/engines/firefox"

    def name(self):
        return "firefox"

    def cmdline(self):
        return ["firefox", "-profile", str(self.profile)]


def test_the_browser_read_by_name_is_not_taken_for_the_one_under_test(tmp_path, monkeypatch):
    retail = _Engine(tmp_path / "retail", 38889)
    ours = _Engine(tmp_path / "ours", 37867)

    class _Tree:
        def children(self, recursive=False):
            return [retail, ours]

    monkeypatch.setattr(psutil, "Process", _Tree)
    monkeypatch.setattr(webfont_probe, "_PROFILES_READ_BY_NAME", set(), raising=False)
    assert webfont_probe.marionette_active_port(retail.profile, timeout=5) == 38889
    assert webfont_probe.marionette_active_port(timeout=5) == 37867

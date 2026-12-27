"""The browser takes commands only from its own client.

Marionette asked for on the command line listens only when the key of the launch is the laboratory's, the one the test
rounds of the project use to read the browser from the inside. With the key of any other session no port opens, and the
page the client drives works as before. The launch with the laboratory key is the control: the same flag, the same
preference and the same wait, and the port is there and answers.
"""
from __future__ import annotations

import time

import pytest
from invisible_core import tracking
from invisible_core.testing.tracking import lab_key

pytestmark = pytest.mark.e2e

ENGINE = "firefox-80"
#: How long after its first page a browser is given to say where Marionette listens. It listens while it starts, before
#: that page, so the same wait serves the launch that has the port and the one that must not.
WAIT_S = 15.0


def _marionette_port(profile):
    """The port in ``MarionetteActivePort`` of ``profile``, which the browser writes once it listens; 0 if it never does."""
    end = time.monotonic() + WAIT_S
    while time.monotonic() < end:
        try:
            text = (profile / "MarionetteActivePort").read_text(encoding="utf-8").strip()
        except OSError:
            text = ""
        if text.isdigit() and int(text) > 0:
            return int(text)
        time.sleep(0.2)
    return 0


@pytest.mark.parametrize("kind, listens", [("lab", True), ("paid", False)], ids=["control", "session"])
def test_marionette_listens_only_for_the_laboratory_key(firefox_binary, engine_at_least, tmp_path, monkeypatch, kind, listens):
    import webfont_probe
    from invisible_playwright import InvisiblePlaywright

    engine_at_least(ENGINE)
    folder = str(tmp_path / "key")
    tracking.save_key(folder, lab_key(kind=kind))
    monkeypatch.setenv("INVISIBLE_TRACKING_DIR", folder)
    monkeypatch.delenv("INVISIBLE_KEY", raising=False)

    with InvisiblePlaywright(seed=8001, binary_path=firefox_binary, humanize=False, headless=True,
                             extra_args=["-marionette"], extra_prefs={"marionette.port": 0}) as browser:
        page = browser.new_page()
        page.goto("data:text/html,<title>driven</title>")
        assert page.title() == "driven"
        profile = webfont_probe._profile_of_the_engine()
        assert profile is not None, "no engine process below this one names its profile: nothing was looked at"
        port = _marionette_port(profile)
        if listens:
            assert port, "Marionette never listened with the laboratory key: the closed case would prove nothing"
            webfont_probe._Marionette(port, timeout=30).close()
        else:
            assert not port, "Marionette listens on port %d in a session that is not the laboratory's" % port

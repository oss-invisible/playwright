"""A key the engine does not take ends the launch at once, and the engine says why.

The engine reads the key of the launch before it opens its command channel. A key signed by a pair that is not the
engine's, and a key of the laboratory that expired longer ago than the days it is still taken, leave the channel closed:
the engine prints the reason and exits with code 1, and the launch raises with both while it starts, with nothing to wait
for.

The client has its own rule for a key that expired: it asks for a new one first, and stops before it starts an engine
when none comes. The second test reads that, then steps the rule aside, so that the refusal it reads is the engine's,
which holds whatever client drives it.
"""
from __future__ import annotations

import base64
import os
import time

import pytest
from invisible_core import tracking
from invisible_core.testing.tracking import SECRET, Signer

from _lab_signer import lab_key

pytestmark = pytest.mark.e2e

ENGINE = "firefox-80"
#: The line the engine prints before it exits, `%s` being why it does not take the key.
REFUSED = "invisible: the command channel stays closed: the tracking key is %s. Run `invisible-playwright key`."
DAY_S = 24 * 3600


def _the_key_of_the_launch(folder, monkeypatch, key):
    tracking.save_key(folder, key)
    monkeypatch.setenv("INVISIBLE_TRACKING_DIR", folder)
    monkeypatch.delenv("INVISIBLE_KEY", raising=False)


def _what_a_launch_raises(binary):
    from invisible_playwright import InvisiblePlaywright

    with pytest.raises(Exception) as raised:
        with InvisiblePlaywright(seed=8001, binary_path=binary, humanize=False, headless=True):
            pytest.fail("the browser took commands with a key it must refuse")
    return str(raised.value)


def _assert_the_engine_refused(said, why):
    assert REFUSED % why in said, said
    # the launch read the end of the engine's process, not a time limit that ran out
    assert "exit code : 1\n" in said or "the browser exited with code 1\n" in said, said


def test_a_key_signed_by_another_pair_closes_the_command_channel(firefox_binary, engine_at_least, tmp_path, monkeypatch):
    engine_at_least(ENGINE)
    # a pair made here and used once, by a signer of its own: a good signature, of a key the engine does not carry
    monkeypatch.setenv(SECRET, base64.urlsafe_b64encode(os.urandom(32)).decode("ascii").rstrip("="))
    _the_key_of_the_launch(str(tmp_path / "key"), monkeypatch, Signer().lab_key())
    _assert_the_engine_refused(_what_a_launch_raises(firefox_binary), "not signed by this engine's key")


def test_a_laboratory_key_past_its_days_closes_the_command_channel(firefox_binary, engine_at_least, tmp_path, monkeypatch):
    engine_at_least(ENGINE)
    # the signature of this run on a key made ten days ago: it expired nine days ago, past the seven it is still taken
    _the_key_of_the_launch(str(tmp_path / "key"), monkeypatch, lab_key(issued=int(time.time()) - 10 * DAY_S))

    # the client stops first, with no engine started
    assert "the tracking key expired and was not renewed" in _what_a_launch_raises(firefox_binary)

    monkeypatch.setattr(tracking, "ensure_key", lambda folder, **_: tracking.read_key(folder))
    _assert_the_engine_refused(_what_a_launch_raises(firefox_binary), "expired")

"""The judge of the proxy 30 ms away takes its reading from the retail browser of the same run.

The judge is the test of ``test_f94_tunnel_cost_e2e.py``: here it reads counted worlds, with no lab and no browser. Ours is held to the IPv6
connection alone, or to what retail opened in that run (retail read [6, 4] once, run 51676694055 of oss-invisible/playwright): never a connection
retail did not open.
"""
from __future__ import annotations

import contextlib

import pytest

import test_f94_tunnel_cost_e2e as f94

pytestmark = pytest.mark.unit


class _Counted:
    def __init__(self, ours, retail):
        self.ours, self.retail = ours, retail

    def ours_behind_the_proxy(self, label):
        return self.ours

    def retail_direct(self, label):
        return self.retail


def test_ours_behind_a_proxy_30_ms_away_is_held_to_what_retail_opened_in_the_same_run(monkeypatch):
    monkeypatch.setattr(f94, "_netem", lambda *a, **k: contextlib.nullcontext())
    judge = f94.test_a_proxy_30_ms_away_adds_no_connection_the_retail_browser_does_not_make
    for ours, retail in (([6], [6]), ([6], [6, 4]), ([6, 4], [6, 4])):
        judge(_Counted(ours, retail))
    for ours, retail in (([6, 4], [6]), ([6, 6, 4], [6, 4]), ([4], [6]), ([4, 6], [6, 4]), ([], [6])):
        with pytest.raises(AssertionError):
            judge(_Counted(ours, retail))
    with pytest.raises(f94.BrokenControl):
        judge(_Counted([6], [4]))

"""The journey keeps, for each leg and each round, what tells who started a navigation, and nothing in the walk changes.

The site keeps the Referer and the four `Sec-Fetch-*` headers of each request as it saw them; the client's driver log and the engine's
navigation log are cut by round (`profile_p4.split_by_round`); and the environment that makes the driver and the engine write them is set
only while the driver starts (`_client_log`) or the browser is launched (`_engine_log`), then put back, so a browser never gets the
variables of the client's driver. No browser: the site is asked with urllib and the logs are written by the test.
"""
from __future__ import annotations

import calendar
import os
import urllib.request

import pytest

from fakeweb import journey_site, profile_p4

pytestmark = pytest.mark.unit


def _epoch(text):
    return calendar.timegm(tuple(int(x) for x in (text[0:4], text[5:7], text[8:10], text[11:13], text[14:16], text[17:19]))) + float(text[19:] or 0)


def test_the_site_keeps_the_referer_and_the_sec_fetch_headers_of_each_request():
    origin_a, _origin_o, stop = journey_site.start((0, 0))
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        headers = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-User": "?1",
                   "Referer": origin_a + "/article/27"}
        opener.open(urllib.request.Request(origin_a + "/", headers=headers), timeout=10).read()
        opener.open(urllib.request.Request(origin_a + "/article/27"), timeout=10).read()
    finally:
        stop()
    records = {r["path"]: r for r in stop.state.records if r.get("ev") == "request"}
    keys = ("referer", "sec_fetch_site", "sec_fetch_mode", "sec_fetch_dest", "sec_fetch_user")
    got = {path: [records[path].get(k, "<no such key>") for k in keys] for path in ("/", "/article/27")}
    assert got["/"] == [origin_a + "/article/27", "same-origin", "navigate", "document", "?1"], \
        "the request that carried them kept %r" % (got["/"],)
    assert got["/article/27"] == [None] * 5, "the request that carried none kept %r, each should be None" % (got["/article/27"],)


def test_each_log_line_goes_to_the_round_it_was_written_in(tmp_path):
    t1, t2 = "2026-12-17 21:33:10.000", "2026-12-17 21:33:20.500"
    steps = [{"round": 1, "n": 1, "t_step_start": _epoch(t1)}, {"round": 1, "n": 2, "t_step_start": _epoch("2026-12-17 21:33:30.000")},
             {"round": 2, "n": 1, "t_step_start": _epoch(t2)}]
    client = (b"2026-12-17T21:33:02.123Z pw:api launch\n"
              b"2026-12-17T21:33:11.000Z pw:api goto\n"
              b"2026-12-17T21:33:12.250Z pw:protocol SEND >\n"
              b"    {\"id\": 3}\n"
              b"2026-12-17T21:33:20.499Z pw:protocol RECV <\n"
              b"2026-12-17T21:33:21.000Z pw:api click\n")
    engine = (b"2026-12-17 21:33:01.500000 UTC - [Parent 1: Main Thread]: D/DocumentChannel start\n"
              b"2026-12-17 21:33:15.000000 UTC - [Parent 1: Main Thread]: V/SessionHistory add\n"
              b"2026-12-17 21:33:20.500000 UTC - [Parent 1: Main Thread]: V/SessionHistory replace\n")
    (tmp_path / "client.log").write_bytes(client)
    (tmp_path / "engine123.moz_log").write_bytes(engine)
    written = profile_p4.split_by_round(str(tmp_path), steps)
    assert written == {"client.log": [0, 1, 2], "engine123.moz_log": [0, 1, 2]}, "the rounds written were %r" % (written,)
    read = lambda rnd, name: (tmp_path / ("round%d" % rnd) / name).read_bytes()
    lines = client.splitlines(keepends=True)
    assert read(0, "client.log") == lines[0]
    assert read(1, "client.log") == b"".join(lines[1:5])
    assert read(2, "client.log") == lines[5]
    lines = engine.splitlines(keepends=True)
    assert [read(r, "engine123.moz_log") for r in (0, 1, 2)] == lines
    assert not (tmp_path / "client.log").exists() and not (tmp_path / "engine123.moz_log").exists()
    assert profile_p4.split_by_round(str(tmp_path), [{"round": 1, "n": 2, "t_step_start": 1.0}]) == {}


def test_the_client_log_is_in_the_environment_only_while_the_driver_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("DEBUG", "something-of-the-user")
    monkeypatch.delenv("DEBUG_FILE", raising=False)
    monkeypatch.delenv("DEBUG_COLORS", raising=False)
    monkeypatch.delenv("MOZ_LOG", raising=False)
    monkeypatch.delenv("MOZ_LOG_FILE", raising=False)
    with profile_p4._client_log(tmp_path, "stock"):
        inside = (os.environ.get("DEBUG"), os.environ.get("DEBUG_COLORS"), os.environ.get("DEBUG_FILE"))
    assert inside == (profile_p4.CLIENT_LOG, "0", os.path.join(str(tmp_path), "stock", "client.log")), "inside it the names were %r" % (inside,)
    after = (os.environ.get("DEBUG"), "DEBUG_COLORS" in os.environ, "DEBUG_FILE" in os.environ)
    assert after == ("something-of-the-user", False, False), "after it the names were %r" % (after,)

    with profile_p4._engine_log("stock", None, tmp_path) as folder:
        assert os.environ["MOZ_LOG"] == profile_p4.NAVIGATION_LOG
        assert os.environ["MOZ_LOG_FILE"] == os.path.join(str(tmp_path), "stock", "engine%PID") and folder == os.path.join(str(tmp_path), "stock")
    assert "MOZ_LOG" not in os.environ and "MOZ_LOG_FILE" not in os.environ
    with profile_p4._engine_log("stock", tmp_path, tmp_path):
        modules = os.environ["MOZ_LOG"].split(",")
    wanted = profile_p4.INPUT_LOG.split(",") + [m for m in profile_p4.NAVIGATION_LOG.split(",") if m != "timestamp"]
    assert modules == wanted and modules.count("timestamp") == 1, "the modules were %r" % (modules,)
    assert "MOZ_LOG" not in os.environ and "MOZ_LOG_FILE" not in os.environ
    with profile_p4._engine_log("stock") as folder:
        assert folder is None and "MOZ_LOG" not in os.environ

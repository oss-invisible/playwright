"""The verdicts of the twin of what a page reads while the client holds the bodies of its responses see each defect, and only a defect.

``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py`` decides in pure functions over the records of a run (retail Firefox 162, ours, and retail launched again): ``_own_problems`` (what is wrong
with the record of one browser), ``_compare`` (ours against retail, the limits measured from retail's own spread in the run), ``_verdict`` (the message, or BROKEN CONTROL when the reference itself
gives no reading) and ``_statistics`` (``load_SMALL``, ``y``, ``x`` and the mean of the lowest 90% of the two times of the cache hits: the duration, and the time from the request to the response). Without a browser, with records made here and with the
records of real runs (``tests/data/bodies_twin/``), this file proves what that verdict says:

* ours that reads as retail does is green;
* each reading that must be the same, or inside its limit, is red when it is not, and the message names the reading: ``estimate()`` that moves in ours, ``usage`` other than retail's, a field
  of a cache hit that differs, the duration of the cache hit, a LARGE load that has 99 entries, a body that is not 1 MiB;
* the limit of the time of a hit is the one of the module docstring: the mean of the lowest 90% of the 200 durations of ours is less than one tick of the page's clock away from that of retail, longer or shorter
  (1 ms), before and after the bodies. Half a tick longer or shorter is green, one tick longer or shorter is red, and one tick longer is red also when one hit of retail took 9 ms (the longest tenth is left out of the
  mean, so a pause of the reference does not widen the limit); the data of a run of the candidate (ours 2, 2, 2, 1, 2 ms against retail's 1 ms, each repeated up to 200 hits) is green, with the
  difference of the two means recorded;
* the time from the request to the response of a hit is judged as the duration is, by the same mean against the same limit, and not hit by hit: ours that reads 1 ms where retail reads 0 on
  some hits is green while the means are less than a tick apart, half a tick longer on every hit is green, one tick longer is red and names this time and not the duration. How many hits read
  exactly 0, ours and retail, is in the message of a red and in the record, and is not judged;
* the load: the verdict judges the readings that ``JUDGED`` names for the system of the run, ``load_SMALL`` and ``y`` on Linux, ``load_SMALL`` on Windows. A judged reading is red, on a
  line of its own that names it, when the median of ours is more than ``MARGIN`` above retail's AND the exact one-sided rank-sum p that ours is longer, over the ``ROUNDS`` values of each
  browser, is at most ``ALPHA`` (``_rank_sum_p``): under the margin it is green though the p separates, and a larger difference that the p does not separate is green. Ours shorter is not
  judged, ``x`` is never judged, and ``y`` is not on Windows. A red for another cause prints the three readings and has no line on the load;
* ``_rank_sum_p`` is the exact test: it equals an enumeration of every split, it is 1/48620 for 9 against 9 with every value of ours above retail's, and it gives the p of the records of the
  published-gate runs and of the Windows 11 desktop that the docstring of the twin states;
* the eight records of the published-gate runs (Linux and Windows, four runs), whose ours is firefox-74 with its network observer in JavaScript, are red on each judged reading and only on
  it, among them the run 49629372938 on Windows, where neither ``x`` nor ``y`` separates the browsers; the three retail against retail records of the desktop are green;
* what retail itself reads in one run is not a finding about ours: each reading of the load is judged against the longer of the two launches of retail of the run, so that the 205 ms and the
  112 ms of retail on the desktop are green whichever came first, ours longer than both is red, the margin is still 5% over the longer one, and the times of a hit stay those of the first launch;
* the two jobs that read a longer load of ours (231.0 against 201.5 ms on Windows, 88.0 against 82.0 ms on Linux) are still red when the second launch of retail is that of another run;
* the record of a run keeps the three readings of both browsers, what ours is longer by, the p and whether the reading is judged, with the system and ``ALPHA``, next to the means of the hits
  (``differences``);
* the server has every body it sends before the first load and a request makes none (a counter on the two generators), and the bytes it serves are the bytes of the generators that made them on each
  request before (sha256 of the bodies, fixed here);
* a retail that does not give the readings of a reference (``estimate()`` that moved, two requests for the cached resource, a LARGE load of 99 entries, bodies that were not all served) is BROKEN
  CONTROL and no finding about ours.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import random
import re
from math import comb
from pathlib import Path

import pytest

import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as twin

pytestmark = pytest.mark.unit

#: The twin's own, not imported from the helper: the proof of a registry row takes the helpers of today beside the twin of the old code, which would not import then.
BrokenControl = twin.BrokenControl


# These verdicts compose no session and declare no proxy. The proof of a registry row runs this file beside the conftest of an older tree, whose two stubs of the launch do not set up with the
# core of today: here they are not used. The guard that keeps a unit test on this machine stays.
@pytest.fixture(autouse=True)
def _offline_session_geo():
    pass


@pytest.fixture(autouse=True)
def _what_the_core_declares_for_a_proxy_is_recorded():
    pass

CASE = "1920x1080-dpr1.0"
PHASES = ["redirect", "domainLookup", "connect", "requestToResponse"]
#: Retail's own values: the hits of each stage last 1 ms; ``ROUNDS`` (18) rounds, the nine values of each reading twice, of the load of the SMALL page (100 to 108, median 104), of ``load_LARGE - load_SMALL`` (10 to 90, median 50) and of
#: ``y`` (1 to 9, median 5). ``_slower`` is longer than every round of retail on ``load_SMALL`` and on ``y`` (``SMALL_OVER`` and ``Y_OVER``: more than the range of retail's rounds), and
#: its ``x`` is ``X_OVER`` (1 ms) over retail's in each round.
RETAIL_HITS = [1.0] * twin.CACHE_HITS
assert twin.ROUNDS % 9 == 0, "the nine values below are repeated to make the rounds"
RETAIL_SMALLS = [100.0 + n for n in range(9)] * (twin.ROUNDS // 9)
RETAIL_DIFFS = [10.0 * (n + 1) for n in range(9)] * (twin.ROUNDS // 9)
RETAIL_YS = [1.0 * (n + 1) for n in range(9)] * (twin.ROUNDS // 9)
ALL_OVER_P = 1 / comb(2 * twin.ROUNDS, twin.ROUNDS)         # every round of ours above every round of retail's: one split in C(2 * ROUNDS, ROUNDS)
MEDIAN_SMALL, MEDIAN_X, MEDIAN_Y = 104.0, 50.0, 5.0
SMALL_OVER = 10.0
Y_OVER = 10.0
X_OVER = 1.0
LONGER = "ours is longer than retail"
STAGES = ["before", "after"]
DATA = Path(__file__).parent / "data" / "bodies_twin"


#: The time from the request to the response of the hits of a stage when nothing else is given: 0 on each, as Firefox 159 reads every hit.
NO_RESPONSE_TIME = [0.0] * twin.CACHE_HITS


def _hit(duration, to_response=0.0):
    """One cache hit: its duration, and ``to_response`` ms from the request to the response, which is one of the phases of zero length only when it is 0."""
    return {"transferSize": 0, "encodedBodySize": twin.CACHED_BYTES, "decodedBodySize": twin.CACHED_BYTES, "zero_phases": list(PHASES if to_response == 0 else PHASES[:3]),
            "requestToResponse": to_response, "duration": duration}


def _round(diff, y, small_load):
    small = {"load": small_load, "count": twin.BODIES, "sizes": [twin.SMALL_BYTES], "durations": [0.1] * twin.BODIES}
    big = {"load": small_load + diff, "count": twin.BODIES, "sizes": [twin.MIB], "durations": [y] * twin.BODIES}
    return {"small": small, "big": big}


def _restat(record):
    """The record's statistics from its rounds and hits, as ``_measure`` makes them."""
    record["statistics"] = twin._statistics(record["rounds"], record["cache_hit"])
    return record


def _record(hits_before=RETAIL_HITS, hits_after=RETAIL_HITS, diffs=RETAIL_DIFFS, ys=RETAIL_YS, smalls=RETAIL_SMALLS, usage=4096, responses_before=NO_RESPONSE_TIME,
            responses_after=NO_RESPONSE_TIME):
    """One browser's record, as ``_measure`` returns it, from the numbers given."""
    record = {"estimate": {"before": {"usage": usage, "quota": 1 << 30}, "after": {"usage": usage, "quota": 1 << 30}},
              "cache_hit": {"before": [_hit(d, r) for d, r in zip(hits_before, responses_before)], "after": [_hit(d, r) for d, r in zip(hits_after, responses_after)]},
              "cached_requests": {"before": 1, "after": 1},
              "bodies": {"asked": twin.BODIES, "served": twin.BODIES, "received": twin.BODIES * twin.MIB},
              "rounds": [_round(diff, y, small) for diff, y, small in zip(diffs, ys, smalls)]}
    return _restat(record)


def _ours(**readings):
    """Ours that reads as retail does, but for the readings given."""
    return _record(**readings)


def _slower(**readings):
    """Ours with ``load_SMALL`` and ``y`` longer than every round of retail's and ``x`` ``X_OVER`` ms over retail's in each round, the other readings as ``_record`` gives them."""
    readings.setdefault("smalls", [small + SMALL_OVER for small in RETAIL_SMALLS])
    readings.setdefault("ys", [y + Y_OVER for y in RETAIL_YS])
    readings.setdefault("diffs", [diff + X_OVER for diff in RETAIL_DIFFS])
    return _record(**readings)


def _problems(retail, ours):
    return twin._verdict(CASE, retail, ours)


def test_ours_that_reads_as_retail_is_green():
    assert _problems(_record(), _ours()) == ""


def test_an_estimate_that_moves_in_ours_is_red_and_names_the_reading():
    ours = _record()
    ours["estimate"]["after"] = {"usage": 4096 + 1, "quota": 1 << 30}
    message = _problems(_record(), ours)
    assert "ours: storage.estimate() moved while the bodies were held" in message, message


@pytest.mark.parametrize("stage", ["before", "after"])
def test_a_usage_that_differs_from_retail_is_red_and_names_the_reading(stage):
    ours = _record()
    ours["estimate"][stage] = {"usage": 8192, "quota": 1 << 30}
    message = _problems(_record(), ours)
    assert "storage.estimate().usage %s the bodies: ours 8192, retail 4096" % stage in message, message


@pytest.mark.parametrize("field,value", [("transferSize", 64), ("encodedBodySize", 1), ("decodedBodySize", 1), ("zero_phases", ["redirect"])])
def test_a_field_of_the_cache_hit_that_differs_is_red_and_names_the_field(field, value):
    ours = _record()
    ours["cache_hit"]["after"][2][field] = value
    message = _problems(_record(), ours)
    assert "hit 3 of %s after the bodies reads %s %r on ours" % (twin.CACHED, field, value) in message, message


def _longer(message):
    """The lines of a message that say ours is longer on a reading of the load, by the reading each names (a reading's line starts with its name)."""
    return [line.strip().split(",", 1)[0] for line in message.split("\n") if LONGER in line]


def _readings_in(message):
    """``[(name, status, system)]`` of the readings of the load that the last line of the message gives, in order, ``status`` being "judged" or "recorded, not judged"."""
    line = message[message.index("the load, "):].split("\n", 1)[0].split(": ", 1)[1]
    return re.findall(r"(?:^|; )(load_SMALL|y|x), [^;]*; the exact one-sided rank-sum p that ours is longer: [0-9.]+ \((judged|recorded, not judged) on (\w+)\)", line)


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_red_for_another_cause_prints_the_three_readings_and_no_line_on_the_load(system, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    ours = _ours()
    ours["estimate"]["after"] = {"usage": 4096 + 1, "quota": 1 << 30}
    message = _problems(_record(), ours)
    assert "ours: storage.estimate() moved while the bodies were held" in message and LONGER not in message, message
    assert "the load, ours against retail (not a finding): load_SMALL, " in message and "; y, " in message and "; x, " in message, message
    judged = {"linux": ["load_SMALL", "y"], "windows": ["load_SMALL"]}[system]
    assert _readings_in(message) == [(name, "judged" if name in judged else "recorded, not judged", system) for name in ("load_SMALL", "y", "x")], message


def _hits_of(stage, durations):
    """Ours with the hits of ONE stage as given, every other reading equal to retail."""
    return _ours(**{"hits_" + stage: durations})


def _tick_longer(stage, extra, retail_hits=RETAIL_HITS):
    """``(retail, ours)``: ours has every hit of the stage ``extra`` ms longer than retail's 1 ms, and retail has the hits given."""
    return _record(hits_before=retail_hits, hits_after=retail_hits), _hits_of(stage, [1.0 + extra] * twin.CACHE_HITS)


@pytest.mark.parametrize("stage", STAGES)
def test_a_cache_hit_half_a_tick_longer_than_retails_is_green(stage):
    retail, ours = _tick_longer(stage, 0.5 * twin.TICK_MS)
    assert _problems(retail, ours) == ""


@pytest.mark.parametrize("stage", STAGES)
def test_a_cache_hit_one_tick_shorter_than_retails_is_red_and_names_the_reading(stage):
    """A page reads a hit that is shorter than retail's as well as one that is longer: the two means are judged both ways."""
    retail = _record(**{"hits_" + stage: [1.0 + twin.TICK_MS] * twin.CACHE_HITS})
    message = _problems(retail, _ours())
    assert ("the duration (responseEnd - startTime) of a cache hit of %s %s the bodies, the mean of the lowest 90%% of 200 hits: ours 1.000 ms, retail 2.000 ms, ours is 1.000 ms shorter"
            % (twin.CACHED, stage)) in message, message
    assert _problems(_record(**{"hits_" + stage: [1.0 + 0.5 * twin.TICK_MS] * twin.CACHE_HITS}), _ours()) == ""


@pytest.mark.parametrize("stage", STAGES)
def test_a_time_to_the_response_one_tick_shorter_than_retails_is_red_and_names_the_reading(stage):
    retail = _record(**{"responses_" + stage: [twin.TICK_MS] * twin.CACHE_HITS})
    message = _problems(retail, _ours())
    assert ("the time from the request to the response (responseStart - requestStart) of a cache hit of %s %s the bodies, the mean of the lowest 90%% of 200 hits: ours 0.000 ms, "
            "retail 1.000 ms, ours is 1.000 ms shorter" % (twin.CACHED, stage)) in message, message
    assert _problems(_record(**{"responses_" + stage: [0.5 * twin.TICK_MS] * twin.CACHE_HITS}), _ours()) == ""


@pytest.mark.parametrize("stage", STAGES)
def test_a_cache_hit_one_tick_longer_than_retails_is_red_and_names_the_reading(stage):
    retail, ours = _tick_longer(stage, twin.TICK_MS)
    message = _problems(retail, ours)
    assert "the duration (responseEnd - startTime) of a cache hit of %s %s the bodies, the mean of the lowest 90%% of 200 hits: ours 2.000 ms, retail 1.000 ms, ours is 1.000 ms longer" % (twin.CACHED, stage) in message, message


@pytest.mark.parametrize("stage", STAGES)
def test_a_cache_hit_one_tick_longer_is_red_though_one_hit_of_retail_took_9_ms(stage):
    """The old limit (retail's median plus the range of its own hits) was 1 + 8 = 9 ms with this one hit and let a hit 1 ms longer pass; the mean of the lowest 90% leaves the 9 ms out."""
    retail, ours = _tick_longer(stage, twin.TICK_MS, retail_hits=[1.0] * (twin.CACHE_HITS - 1) + [9.0])
    assert retail["statistics"]["hit"][stage] == 1.0
    message = _problems(retail, ours)
    assert "the duration (responseEnd - startTime) of a cache hit of %s %s the bodies" % (twin.CACHED, stage) in message, message


@pytest.mark.parametrize("stage", STAGES)
def test_the_hits_of_a_run_of_the_candidate_are_green_and_the_difference_is_recorded(stage):
    """Ours 2, 2, 2, 1, 2 ms against retail's 1 ms, each repeated up to 200 hits: the mean of the lowest 90% is 1.778 ms, 0.8 ms (to a tenth) longer than retail's and under one tick."""
    retail = _record()
    ours = _hits_of(stage, [2.0, 2.0, 2.0, 1.0, 2.0] * (twin.CACHE_HITS // 5))
    assert _problems(retail, ours) == ""
    recorded = twin._hit_difference(retail, ours)
    assert round(recorded[stage]["difference_ms"], 1) == 0.8 and recorded[stage]["retail_ms"] == 1.0, recorded
    other = "after" if stage == "before" else "before"
    assert recorded[other]["difference_ms"] == 0.0, recorded


def _every_other(extra):
    """The times from the request to the response of a stage where half of the hits read ``extra`` ms and the others 0."""
    return [0.0, extra] * (twin.CACHE_HITS // 2)


@pytest.mark.parametrize("stage", STAGES)
def test_a_hit_that_reads_a_response_time_where_retails_reads_0_is_green_while_the_means_are_under_a_tick_apart(stage):
    """The regression row: a hit of Firefox 162 has a response time of its own and reads exactly 0 only when both ends fall in one tick. The verdict that compared which phases are zero hit by
    hit was red for every hit where retail read 0 and ours did not (and the other way round)."""
    retail = _record(**{"responses_" + stage: _every_other(twin.TICK_MS)[::-1]})
    ours = _ours(**{"responses_" + stage: _every_other(twin.TICK_MS)})
    assert _problems(retail, ours) == ""


@pytest.mark.parametrize("stage", STAGES)
def test_a_time_to_the_response_half_a_tick_longer_than_retails_is_green(stage):
    assert _problems(_record(), _ours(**{"responses_" + stage: [0.5 * twin.TICK_MS] * twin.CACHE_HITS})) == ""


@pytest.mark.parametrize("stage", STAGES)
def test_a_time_to_the_response_one_tick_longer_than_retails_is_red_and_names_the_reading(stage):
    message = _problems(_record(), _ours(**{"responses_" + stage: [twin.TICK_MS] * twin.CACHE_HITS}))
    assert ("the time from the request to the response (responseStart - requestStart) of a cache hit of %s %s the bodies, the mean of the lowest 90%% of 200 hits: ours 1.000 ms, retail 0.000 ms, "
            "ours is 1.000 ms longer" % (twin.CACHED, stage)) in message, message
    assert "reads zero_phases" not in message and "the duration (" not in message, message


def test_how_many_hits_read_exactly_0_is_told_and_kept_and_not_judged():
    """Retail reads 0 on every hit and ours on none, half a tick each: green. Beside a red of another reading the message tells the counts."""
    retail, ours = _record(), _ours(responses_before=[0.5 * twin.TICK_MS] * twin.CACHE_HITS)
    assert _problems(retail, ours) == ""
    kept = twin._differences(retail, ours)["cache_hit_request_to_response"]
    assert kept["before"] == {"retail_ms": 0.0, "ours_ms": 0.5, "difference_ms": 0.5, "retail_zero": 200, "ours_zero": 0}, kept
    assert kept["after"] == {"retail_ms": 0.0, "ours_ms": 0.0, "difference_ms": 0.0, "retail_zero": 200, "ours_zero": 200}, kept
    ours["estimate"]["after"] = {"usage": 4096 + 1, "quota": 1 << 30}
    message = _problems(retail, ours)
    assert "reads exactly 0 (not judged): before the bodies ours 0 of 200, retail 200 of 200; after the bodies ours 200 of 200, retail 200 of 200" in message, message


def test_the_low_mean_leaves_out_the_longest_tenth():
    assert twin._low_mean(list(range(200, 0, -1))) == 90.5          # 1..180
    assert twin._low_mean([1.0] * 180 + [100.0] * 20) == 1.0
    assert twin._low_mean([4.0]) == 4.0


def test_a_large_load_with_99_entries_in_ours_is_red_and_names_the_page():
    ours = _record()
    ours["rounds"][2]["big"]["count"] = twin.BODIES - 1
    message = _problems(_record(), ours)
    assert "ours: round 2, LARGE page: 99 script entries of encodedBodySize" in message, message


def test_a_body_that_is_not_1_mib_in_ours_is_red_and_names_the_size():
    ours = _record()
    ours["rounds"][0]["big"]["sizes"] = [twin.MIB - 1]
    message = _problems(_record(), ours)
    assert "ours: round 0, LARGE page: 100 script entries of encodedBodySize [%d]" % (twin.MIB - 1) in message, message


def _estimate_moved(record):
    record["estimate"]["after"] = {"usage": 5000, "quota": 1 << 30}


def _two_requests(record):
    record["cached_requests"]["after"] = 2


def _large_99(record):
    record["rounds"][1]["big"]["count"] = twin.BODIES - 1


def _bodies_missing(record):
    record["bodies"]["served"] = twin.BODIES - 1


@pytest.mark.parametrize("damage", [_estimate_moved, _two_requests, _large_99, _bodies_missing], ids=lambda f: f.__name__)
def test_a_retail_that_does_not_give_the_readings_is_a_broken_control(damage):
    retail = _record()
    damage(retail)
    with pytest.raises(BrokenControl, match="BROKEN CONTROL, no finding about ours"):
        _problems(retail, _record())


def test_the_statistics_are_the_medians_of_the_three_readings_and_the_low_mean_the_limits_are_made_of():
    before, after = [float(n) for n in range(200, 0, -1)], [1.0] * 180 + [100.0] * 20
    record = _record(hits_before=before, hits_after=after)
    stats = record["statistics"]
    assert stats["load_SMALL"] == MEDIAN_SMALL and stats["small_loads"] == RETAIL_SMALLS
    assert stats["x"] == MEDIAN_X and stats["load_diffs"] == RETAIL_DIFFS
    assert stats["y"] == MEDIAN_Y and stats["y_by_round"] == RETAIL_YS
    assert stats["hit"] == {"before": 90.5, "after": 1.0}
    assert stats["hit_durations"] == {"before": before, "after": after}


@pytest.mark.parametrize("system,judged", [("linux", {"load_SMALL": True, "y": True, "x": False}), ("windows", {"load_SMALL": True, "y": False, "x": False})])
def test_the_record_keeps_the_three_readings_the_difference_the_p_and_what_is_judged(system, judged, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    known = twin._differences(_record(), _slower())
    assert known["system"] == system and known["alpha"] == 1 / 1000 and known["margin"] == 0.05, known
    load = known["load_median"]
    assert list(load) == ["load_SMALL", "y", "x"] and {name: load[name]["judged"] for name in load} == judged, load
    assert {name: (load[name]["retail_ms"], load[name]["ours_ms"]) for name in load} == {"load_SMALL": (MEDIAN_SMALL, MEDIAN_SMALL + SMALL_OVER), "y": (MEDIAN_Y, MEDIAN_Y + Y_OVER),
                                                                                         "x": (MEDIAN_X, MEDIAN_X + X_OVER)}, load
    assert [load[name]["difference_ms"] for name in load] == [SMALL_OVER, Y_OVER, X_OVER], load
    assert load["load_SMALL"]["p"] == ALL_OVER_P and load["y"]["p"] == ALL_OVER_P, load       # every one of the ROUNDS values of ours above every one of retail's
    assert load["x"]["p"] > twin.ALPHA, load        # x of ours is 1 ms over retail's, inside the spread of the rounds: the p does not separate them
    assert known["cache_hit_mean"] == {stage: {"retail_ms": 1.0, "ours_ms": 1.0, "difference_ms": 0.0} for stage in STAGES}


def test_the_record_keeps_every_reading_when_only_one_shows_the_difference(monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", "linux", raising=False)
    known = twin._differences(_record(), _slower(ys=RETAIL_YS, diffs=RETAIL_DIFFS))        # load_SMALL longer; y and x as retail's
    load = known["load_median"]
    assert load["load_SMALL"]["difference_ms"] == SMALL_OVER and load["load_SMALL"]["p"] == ALL_OVER_P and load["load_SMALL"]["judged"], load
    assert load["y"] == {"retail_ms": MEDIAN_Y, "ours_ms": MEDIAN_Y, "difference_ms": 0.0, "p": load["y"]["p"], "judged": True} and load["y"]["p"] > twin.ALPHA, load
    assert load["x"] == {"retail_ms": MEDIAN_X, "ours_ms": MEDIAN_X, "difference_ms": 0.0, "p": load["x"]["p"], "judged": False} and load["x"]["p"] > twin.ALPHA, load


class _Generators:
    """What the two generators of the bodies are asked: a counter on ``_noise`` and on ``_comment`` of the module under test."""

    def __init__(self, monkeypatch):
        self.calls = []
        for name in ("_noise", "_comment"):
            monkeypatch.setattr(twin, name, self._counting(name, getattr(twin, name)))

    def _counting(self, name, original):
        def counted(*args):
            self.calls.append(name)
            return original(*args)
        return counted


def test_the_site_has_every_body_before_the_first_load_and_a_request_makes_none(monkeypatch):
    generators = _Generators(monkeypatch)
    site = twin._Site()         # not entered: no server, no browser, no load yet
    assert sorted(set(generators.calls)) == ["_comment", "_noise"], generators.calls
    assert generators.calls.count("_noise") == twin.BODIES and generators.calls.count("_comment") == 2 * twin.BODIES, "the site made %d bodies of the 300" % len(generators.calls)
    made = len(generators.calls)
    for path in ["/body/0.bin", "/body/%d.bin" % (twin.BODIES - 1), "/script-big/5.js", "/script-big/5.js", "/script-small/5.js", twin.CACHED, "/page-a", "/page-big", "/page-small",
                 "/script-big/%d.js" % twin.BODIES]:
        site._answer(path)
    assert len(generators.calls) == made, "a request called a generator: %s" % generators.calls[made:]


#: The bytes the server sent when it made each body as it was asked for (sha256, from the generators of the commit before the bodies were made once), for the first, a middle and the last of each
#: kind, and for the noise and the cached resource.
SHA256 = {
    "/script-big/0.js": "2fd7a599accfecd0f61ceacf8704ddb273b49fef8e849ce33bd558019841e347",
    "/script-big/7.js": "80f0bbd2dc41be7d29ccde7a14e07c99067ca5063e22f2da5f8cac41e1bbd95c",
    "/script-big/99.js": "27783c86b2ee2dd7b4c652dcc290d2078d0cb2f824a81a19a620f3b3f8477ba4",
    "/script-small/0.js": "55d0282734d79fe0b71287e61752eabcaf3512d59e27f54c062a75bf327ba5e1",
    "/script-small/7.js": "ec98902d3d538fd6ca189b480bfefbf5139d3a6c3cff2c414bd8b9b09f7e7cd6",
    "/script-small/99.js": "0e8dd677cb4de6765d62134c2796dd64588b16fe618d0674a7c1ce4590fb8445",
    "/body/7.bin": "7fec2cf901ba99c7efba2d994bdf70be81bc5fe645dca13ae8e66960518f3301",
    "/cached.bin": "b95c08a0573bd8ed1ed881662c61e4e9ef7c23d117975881033c266793eadd34",
}
SIZES = {"/script-big": twin.MIB, "/script-small": twin.SMALL_BYTES, "/body": twin.MIB, "/cached.bin": twin.CACHED_BYTES}


@pytest.fixture(scope="module")
def site():
    return twin._Site()


@pytest.mark.parametrize("path", sorted(SHA256))
def test_the_bytes_the_server_sends_are_the_bytes_of_before(site, path):
    status, ctype, cache, body = site._answer(path)
    assert status == 200 and len(body) == SIZES[path.rsplit("/", 1)[0] or path], (path, status, len(body))
    assert hashlib.sha256(body).hexdigest() == SHA256[path], path


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
#  The verdict on the load, over the rounds of each browser (exact one-sided rank-sum p), by system
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
def _fixture(name):
    """The records of a real run (``tests/data/bodies_twin/SOURCES.md``), with the statistics that the test computes from their rounds and hits. In the runs of Firefox 159 every hit
    reads 0 from the request to the response: their reduction keeps that as the phase of zero length and not as a number, which is written back here. The later records have the number."""
    records = json.loads((DATA / (name + ".json")).read_text(encoding="utf-8"))
    for record in records.values():
        for hits in record["cache_hit"].values():
            for hit in hits:
                phase = getattr(twin, "TIMED_PHASE", "requestToResponse")  # a twin that did not judge this phase has no name for it
                if phase not in hit:
                    assert phase in hit["zero_phases"], (name, hit)
                    hit[phase] = 0.0
        record["statistics"] = twin._statistics(record["rounds"], record["cache_hit"])
    return records


GATE_RUNS = [("49535381093", "linux"), ("49535381093", "windows"), ("49589094287", "linux"), ("49589094287", "windows"), ("49603772095", "linux"), ("49603772095", "windows"),
             ("49629372938", "linux"), ("49629372938", "windows")]


@pytest.mark.parametrize("run,system", GATE_RUNS, ids=["%s-%s" % pair for pair in GATE_RUNS])
def test_a_published_gate_run_of_the_observer_in_javascript_is_red_on_the_judged_readings_only(run, system, monkeypatch):
    """The regression row: on the run 49629372938 on Windows neither ``x`` (350 against 352 ms) nor ``y`` (3 against 3 ms) separates the browsers, and a verdict that read them there was
    wrong. ``load_SMALL`` of ours is 127% longer in that run, and it is the one line of the load."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    records = _fixture("gate-%s-%s" % (run, system))
    message = twin._verdict(CASE, records["retail"], records["ours"])
    judged = getattr(twin, "JUDGED", None)
    assert judged is not None and _longer(message) == list(judged[system]), "the readings of the load are not judged by system: %s" % message
    assert "the load, every reading of (b), ours against retail: " in message and [reading[0] for reading in _readings_in(message)] == ["load_SMALL", "y", "x"], message


@pytest.mark.parametrize("number", [1, 2, 3])
@pytest.mark.parametrize("system", ["linux", "windows"])
def test_retail_against_retail_is_green(system, number, monkeypatch):
    """The same browser launched twice (an A/A, Windows 11 desktop): medians up to 45% apart on ``load_SMALL`` and 100% apart on ``y``, never longer with a p at most ``ALPHA``."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    records = _fixture("desktop-windows11-%d" % number)
    message = twin._verdict(CASE, records["retail"], records["retail2"])
    assert message == "", message


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_the_desktop_where_only_y_separates_the_browsers_is_red_on_y_on_linux_alone(system, monkeypatch):
    """Windows 11 desktop, run 1: ``load_SMALL`` 4% shorter on ours, ``y`` 13 against 2 ms with p 0.0002. ``y`` is judged on Linux and not on Windows."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    records = _fixture("desktop-windows11-1")
    message = twin._verdict(CASE, records["retail"], records["ours"])
    assert _longer(message) == (["y"] if system == "linux" else []), message


# ---------------------------------------------------------------------------------------------------------------------------------------------------------
#  Retail launched twice in the same run: what retail itself reads is not a finding about ours
# ---------------------------------------------------------------------------------------------------------------------------------------------------------
#: The two launches of retail of desktop run 1, in both orders: load_SMALL 205 ms in one and 112 ms in the other.
BOTH_ORDERS = pytest.mark.parametrize("first,again", [("retail", "retail2"), ("retail2", "retail")], ids=["205-then-112", "112-then-205"])


@BOTH_ORDERS
@pytest.mark.parametrize("system", ["linux", "windows"])
def test_what_retail_also_read_in_the_same_run_is_green_whichever_launch_came_first(system, first, again, monkeypatch):
    """Retail against retail: 205 ms against 112 ms on load_SMALL, p 0.00025. Judged against the 112 ms alone, a browser that reads the 205 ms of retail is red with no defect in it."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    records = _fixture("desktop-windows11-1")
    assert [records[name]["statistics"]["load_SMALL"] for name in ("retail", "retail2")] == [205, 112]
    assert twin._verdict(CASE, records[first], records["retail"], records[again]) == ""
    assert twin._verdict(CASE, records[first], records["retail2"], records[again]) == ""


@BOTH_ORDERS
@pytest.mark.parametrize("system", ["linux", "windows"])
def test_the_desktop_run_of_three_launches_is_judged_against_the_longer_of_retails_two(system, first, again, monkeypatch):
    """The same run with its three launches: ours read 196 ms on load_SMALL, under the longer launch of retail, and 13 ms on y, over both launches of retail (2 and 4 ms): y is the one
    finding, and only where it is judged."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    records = _fixture("desktop-windows11-1")
    message = twin._verdict(CASE, records[first], records["ours"], records[again])
    assert _longer(message) == (["y"] if system == "linux" else []), message


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_ours_longer_than_both_launches_of_retail_is_red_on_every_judged_reading(system, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    message = twin._verdict(CASE, _record(), _slower(), _record())
    assert _longer(message) == list(twin.JUDGED[system]), message


#: The load of the SMALL page that ours read longer in one job of each system (``f419-<system>.json``): ours, the launch of retail of the same job, and the launch of retail of another run
#: of the same leg (no run of CI launched retail twice; ``SOURCES.md``), with the three medians.
LONGER_LOAD_RUNS = pytest.mark.parametrize("system,ours_ms,retail_ms,again_ms", [("windows", 231.0, 201.5, 177.0), ("linux", 88.0, 82.0, 81.5)], ids=["windows", "linux"])


@LONGER_LOAD_RUNS
@pytest.mark.parametrize("swapped", [False, True], ids=["own-job-first", "own-job-second"])
def test_the_runs_that_read_a_longer_load_of_ours_stay_red_against_two_launches_of_retail(system, ours_ms, retail_ms, again_ms, swapped, monkeypatch):
    """The defect the margin is for: ours 231.0 ms against 201.5 ms on Windows and 88.0 against 82.0 ms on Linux. With a second launch of retail to take the longer of, it is still red."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    records = _fixture("f419-" + system)
    assert [records[name]["statistics"]["load_SMALL"] for name in ("ours", "retail", "retail2")] == pytest.approx([ours_ms, retail_ms, again_ms], abs=0.25)
    first, again = ("retail2", "retail") if swapped else ("retail", "retail2")
    message = twin._verdict(CASE, records[first], records["ours"], records[again])
    assert "load_SMALL" in _longer(message), message


#: A second launch of retail 50 ms longer on the load of the SMALL page than ``TIGHT_SMALLS``: 5% of its median is 7.5 ms.
TIGHT_AGAIN = [100.0 + 0.001 * n + 50.0 for n in range(twin.ROUNDS)]


@pytest.mark.parametrize("swapped", [False, True], ids=["longer-second", "longer-first"])
@pytest.mark.parametrize("system", ["linux", "windows"])
@pytest.mark.parametrize("over,red", [(7.0, False), (8.0, True)])
def test_the_margin_is_five_percent_over_the_longer_launch_of_retail_and_no_more(system, over, red, swapped, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    launches = [_record(smalls=TIGHT_SMALLS), _record(smalls=TIGHT_AGAIN)]
    first, again = launches[::-1] if swapped else launches
    message = twin._verdict(CASE, first, _ours(smalls=[small + over for small in TIGHT_AGAIN]), again)
    assert _longer(message) == (["load_SMALL"] if red else []), message


def test_the_second_launch_of_retail_does_not_widen_the_time_of_a_hit():
    slow = [2.0] * twin.CACHE_HITS
    message = twin._verdict(CASE, _record(), _ours(hits_before=slow, hits_after=slow), _record(hits_before=slow, hits_after=slow))
    assert "the duration (responseEnd - startTime) of a cache hit" in message, message


def test_a_second_launch_of_retail_that_is_no_reference_is_broken_control():
    again = _record()
    again["estimate"]["after"] = {"usage": 4096 + 1, "quota": 1 << 30}
    with pytest.raises(BrokenControl, match="launched again"):
        twin._verdict(CASE, _record(), _ours(), again)


def test_the_record_and_the_red_say_both_launches_of_retail(monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", "linux", raising=False)
    first, again = _record(smalls=TIGHT_SMALLS), _record(smalls=TIGHT_AGAIN)
    ours = _ours(smalls=[small + 8.0 for small in TIGHT_AGAIN])
    load = twin._differences(first, ours, again)["load_median"]["load_SMALL"]
    assert load["retail_launches_ms"] == [first["statistics"]["load_SMALL"], again["statistics"]["load_SMALL"]], load
    assert load["retail_ms"] == again["statistics"]["load_SMALL"], load
    message = twin._verdict(CASE, first, ours, again)
    assert "retail %.1f ms (the longer of its two launches, %.1f and %.1f ms)" % (load["retail_ms"], *load["retail_launches_ms"]) in message, message


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_load_small_longer_than_retails_is_red_and_names_it(system, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    message = _problems(_record(), _slower(ys=RETAIL_YS))
    assert _longer(message) == ["load_SMALL"], message
    assert "load_SMALL, the load (loadEventStart) of the SMALL page of 100 scripts of 1 KiB, the median of %d rounds: ours 114.0 ms, retail 104.0 ms, ours less retail 10.0 ms" % twin.ROUNDS in message, message


def test_y_longer_than_retails_is_red_on_linux_and_recorded_on_windows(monkeypatch):
    ours = _slower(smalls=RETAIL_SMALLS)
    monkeypatch.setattr(twin, "SYSTEM", "linux", raising=False)
    message = _problems(_record(), ours)
    assert _longer(message) == ["y"], message
    assert "y, the median of responseEnd - responseStart of the 100 scripts of 1 MiB of the LARGE page, the median of %d rounds: ours 15.0 ms, retail 5.0 ms" % twin.ROUNDS in message, message
    monkeypatch.setattr(twin, "SYSTEM", "windows", raising=False)
    message = _problems(_record(), ours)
    assert message == "", message


#: ``ROUNDS`` loads of 100 ms, each 1 us apart: any load that is longer by more than that is above every one of them.
TIGHT_SMALLS = [100.0 + 0.001 * n for n in range(twin.ROUNDS)]


@pytest.mark.parametrize("system", ["linux", "windows"])
@pytest.mark.parametrize("longer,red", [(4.0, False), (6.0, True)])
def test_the_margin_of_a_load_is_five_percent_of_retails_median(system, longer, red, monkeypatch):
    """Every round of ours above every round of retail's, so the p is the smallest there is: what makes the verdict is the margin."""
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    retail, ours = _record(smalls=TIGHT_SMALLS), _ours(smalls=[small + longer for small in TIGHT_SMALLS])
    assert twin._differences(retail, ours)["load_median"]["load_SMALL"]["p"] == ALL_OVER_P
    message = _problems(retail, ours)
    assert _longer(message) == (["load_SMALL"] if red else []), message


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_load_past_the_margin_that_the_p_does_not_separate_is_green(system, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    spread = [100.0 * (n + 1) for n in range(9)] * (twin.ROUNDS // 9)
    retail, ours = _record(smalls=spread), _ours(smalls=[small + 60.0 for small in spread])
    load = twin._differences(retail, ours)["load_median"]["load_SMALL"]
    assert load["ours_ms"] > load["retail_ms"] * (1 + twin.MARGIN) and load["p"] > twin.ALPHA, load
    assert _problems(retail, ours) == ""


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_ours_shorter_than_retail_and_an_x_of_ours_are_not_judged(system, monkeypatch):
    monkeypatch.setattr(twin, "SYSTEM", system, raising=False)
    shorter = _ours(smalls=[small - SMALL_OVER for small in RETAIL_SMALLS], diffs=[diff + 2 * max(RETAIL_DIFFS) for diff in RETAIL_DIFFS])
    assert shorter["statistics"]["load_SMALL"] < MEDIAN_SMALL and shorter["statistics"]["x"] > MEDIAN_X
    message = _problems(_record(), shorter)
    assert message == "", message


def _brute(retail, ours):
    """The one-sided p by enumeration: the share of the ways to pick ``len(ours)`` of the pooled values whose U (pairs with the chosen value above, ties half) is at least the observed U."""
    pool = list(retail) + list(ours)

    def u(chosen):
        mine = [pool[i] for i in chosen]
        rest = [pool[i] for i in range(len(pool)) if i not in chosen]
        return sum((a > b) + 0.5 * (a == b) for a in mine for b in rest)

    observed = u(set(range(len(retail), len(pool))))
    splits = [u(set(chosen)) for chosen in itertools.combinations(range(len(pool)), len(ours))]
    return sum(value >= observed for value in splits) / len(splits)


@pytest.mark.parametrize("seed", range(12))
def test_the_rank_sum_p_is_the_enumeration_of_every_split_with_ties(seed):
    rng = random.Random(seed)
    retail = [float(rng.randint(0, 5)) for _ in range(rng.randint(1, 6))]
    ours = [float(rng.randint(0, 5)) for _ in range(rng.randint(1, 6))]
    assert twin._rank_sum_p(retail, ours) == pytest.approx(_brute(retail, ours), abs=1e-12), (retail, ours)


def test_the_rank_sum_p_at_its_ends():
    nine = [float(n) for n in range(9)]
    assert twin._rank_sum_p(nine, [value + 100 for value in nine]) == 1 / 48620          # every one of ours above every one of retail's: one split in C(18, 9)
    assert twin._rank_sum_p([value + 100 for value in nine], nine) == 1.0                  # every one of ours below
    assert twin._rank_sum_p([3.0] * 9, [3.0] * 9) == 1.0                                   # every value tied: every split has the observed sum
    assert twin._rank_sum_p(nine, nine) > 0.5                                              # the same values in both: ours is not longer, and the p says so
    assert twin._rank_sum_p(nine[:6], nine[:6]) == pytest.approx(_brute(nine[:6], nine[:6]), abs=1e-12)


#: The p of the records of real runs, from the proof table of the docstring of the twin: (fixture, browser against retail, reading, p to five decimals).
PROOF = [("gate-49629372938-windows", "ours", "load_SMALL", 0.00002), ("gate-49629372938-windows", "ours", "y", 0.58552), ("gate-49629372938-windows", "ours", "x", 0.47528),
         ("gate-49589094287-windows", "ours", "x", 0.00889), ("gate-49589094287-windows", "ours", "load_SMALL", 0.00004),
         ("gate-49535381093-linux", "ours", "y", 0.00002), ("gate-49535381093-linux", "ours", "x", 0.85134),
         ("desktop-windows11-1", "ours", "load_SMALL", 0.60191), ("desktop-windows11-1", "ours", "y", 0.00023),
         ("desktop-windows11-2", "retail2", "x", 0.00508)]


@pytest.mark.parametrize("name,browser,reading,expected", PROOF, ids=["%s-%s-%s" % row[:3] for row in PROOF])
def test_the_rank_sum_p_of_a_real_record_is_the_published_one(name, browser, reading, expected):
    records = _fixture(name)
    p = twin._rank_sum_p(twin._rounds_of(records["retail"], reading), twin._rounds_of(records[browser], reading))
    assert round(p, 5) == expected, p

"""The verdict of ``test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py`` is green on two browsers that read the same and red on each difference it is there for, and the judge of
the times of that page (``scripts/ci_two_looks.py``) is green where the ceilings and floors of F372 were once red on the machine of a job, without a browser."""
from __future__ import annotations

import copy
import statistics

import _two_looks_records as records
import pytest
import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as twin

pytestmark = pytest.mark.unit


_IDENTITY = [["user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:162.0) Gecko/20100101 Firefox/162.0"], ["accept-language", "en-US,en;q=0.5"]]
#: The headers of the two requests of run 51609069431, the ones the grouping reads.
_GOTO = {"sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "sec-fetch-site": "none", "sec-fetch-user": "?1"}
_BACKGROUND = {"sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "sec-fetch-site": "none", "pragma": "no-cache", "cache-control": "no-cache"}


def _sent():
    """The headers of a load in the background as ``_seen`` keeps them."""
    return [list(pair) for pair in _IDENTITY] + [[name, value] for name, value in _BACKGROUND.items()]


def _record():
    loads = [{"types": ["navigation"], "snapshots": ["<html>a</html>"] * (len(twin.SNAPSHOTS) if n < twin.DOCUMENT_LOADS else 2),
              "times": {name: 100.0 + n for name in twin.TIMES}} for n in range(twin.LOADS)]
    return {"loads": loads, "gotos": twin.LOADS, "seconds": 343.0, "requests": ["/page"] * twin.LOADS, "identity": [[value for _, value in _IDENTITY]],
            "background": [_sent()], "neither": []}


def test_the_load_in_the_background_on_both_is_green():
    assert twin._verdict(_record(), _record()) == []


def test_another_identity_on_retail_alone_is_green():
    retail = _record()
    retail["background"][0][0][1] = retail["identity"][0][0] = "Mozilla/5.0 (X11; Linux x86_64; rv:162.0) Gecko/20100101 Firefox/162.0"
    assert twin._verdict(retail, _record()) == []


@pytest.mark.parametrize("who", ["ours", "retail"])
@pytest.mark.parametrize("sent, seconds", [(1, 299.0), (2, 599.0)], ids=["before-the-first-tick", "two-in-one-tick"])
def test_more_loads_in_the_background_than_ticks_is_red(who, sent, seconds):
    records_of = {"ours": _record(), "retail": _record()}
    records_of[who]["background"], records_of[who]["seconds"] = [_sent() for _ in range(sent)], seconds
    assert "at most one for each" in "\n".join(twin._verdict(records_of["retail"], records_of["ours"]))


def test_a_retail_that_sends_no_load_in_the_background_is_a_broken_control():
    retail = _record()
    retail["background"] = []
    with pytest.raises(twin.BrokenControl):
        twin._verdict(retail, _record())


def test_a_goto_that_neither_browser_asks_for_is_red():
    retail, ours = _record(), _record()
    retail["requests"].pop()
    ours["requests"].pop()
    assert "one each of 40" in "\n".join(twin._verdict(retail, ours))


@pytest.mark.parametrize("path, headers, group", [
    ("/page", _GOTO, "goto"),
    ("/page", _BACKGROUND, "background"),
    ("/model", _GOTO, "neither"),
    ("/page", dict(_GOTO, pragma="no-cache"), "neither"),
    ("/page", dict(_BACKGROUND, cookie="a=1"), "neither"),
    ("/page", {name: value for name, value in _BACKGROUND.items() if name != "pragma"}, "neither"),
    ("/page", {name: value for name, value in _GOTO.items() if name != "sec-fetch-user"}, "neither"),
    ("/page", dict(_BACKGROUND, **{"sec-fetch-dest": "image"}), "neither"),
], ids=["goto", "background", "other-path", "goto-with-no-cache", "background-with-cookie", "background-without-pragma", "goto-without-user", "background-not-a-document"])
def test_a_request_is_of_one_group_by_its_headers(path, headers, group):
    assert twin._group(path, headers) == group
    assert twin._seen([(path, headers), ("/favicon.ico", {})])["requests"] == (["/page"] if group == "goto" else [])


def test_the_headers_of_a_load_in_the_background_are_kept_in_their_order_without_the_host():
    seen = twin._seen([("/page", dict({"host": "127.0.0.1:1", "user-agent": "a"}, **_GOTO)), ("/page", dict({"host": "127.0.0.1:1", "user-agent": "a"}, **_BACKGROUND))])
    assert seen["identity"] == [["a", None]]
    assert seen["background"] == [[["user-agent", "a"]] + [[name, value] for name, value in _BACKGROUND.items()]]


@pytest.mark.parametrize("change, word", [
    (lambda r: r["requests"].append("/model"), "requests"),
    (lambda r: r.__setitem__("background", []), "ours sent no load in the background"),
    (lambda r: r["background"][0].append(["x-more", "1"]), "not made as retail makes it"),
    (lambda r: r["background"][0].reverse(), "not made as retail makes it"),
    (lambda r: r["background"][0][0].__setitem__(1, "another"), "names another browser than the pages"),
    (lambda r: r["neither"].append(("/model", [])), "neither of a goto nor a load in the background"),
    (lambda r: r["loads"][3]["snapshots"].__setitem__(2, "<html>b</html>"), "document"),
    (lambda r: r["loads"][30]["snapshots"].__setitem__(1, "<html>b</html>"), "load 31: the document"),
    (lambda r: r["loads"][3]["snapshots"].pop(), "load 4: the page read its document 2 times (3 expected)"),
    (lambda r: r["loads"][30]["snapshots"].pop(), "load 31: the page read its document 1 times (2 expected)"),
    (lambda r: r["loads"][0]["types"].append("longtask"), "entry types"),
], ids=["requests", "ours-no-background", "background-header-more", "background-order", "background-identity", "neither-group", "document", "document-timed-load",
        "readings-missing", "readings-missing-timed", "entry-types"])
def test_a_difference_is_red(change, word):
    ours = copy.deepcopy(_record())
    change(ours)
    problems = twin._verdict(_record(), ours)
    assert problems and word in "\n".join(problems), problems


@pytest.mark.parametrize("retail_ms, longer, red", [(48.0, 32.0, False), (48.0, 44.0, True), (96.0, 64.0, False), (38.0, 35.0, True)],
                         ids=["slow-machine-inside", "slow-machine-over", "twice-as-slow-inside", "engine-77"])
def test_the_ceiling_of_a_new_page_under_windows_follows_the_time_of_retail(tmp_path, monkeypatch, retail_ms, longer, red):
    cfg = records.config({"windows/new-page": {"load": {"retail": records.entry(1.6, 0.03, 0.05)}}})
    published = records.as_declared(cfg, "windows/new-page", "load", retail_ms)
    arms = {"retail": {"load": retail_ms}, "published": {"load": published}, "candidate": {"load": retail_ms + longer}}
    assert records.red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


@pytest.mark.parametrize("name, retail_ms, longer, red", [("dom_content_loaded", 9.5, 7.95, False), ("load", 16.0, 8.6, False), ("dom_content_loaded", 80.0, 0.0, True),
                                                          ("load", 130.0, 0.0, True)], ids=["dcl-slow-job-51823879333", "load-slow-job-51823879333", "dcl-gone", "load-gone"])
def test_the_ceilings_of_the_same_page_under_windows_follow_the_time_of_retail(tmp_path, monkeypatch, name, retail_ms, longer, red):
    """The job of run 51823879333 was red on ceilings in ms: its machine is slower, and as a ratio to retail it reads what is declared. The shares, noises and margins are the ones that job was judged
    with, of ci/two-looks.json at 5007b5c27, written here: the file of the tree holds what is declared of the version under test, which may declare no difference at all."""
    share, noise, margin = {"dom_content_loaded": (1.769, 0.025, 0.06), "load": (1.539, 0.023, 0.05)}[name]
    cfg = records.config({"windows/same-page": {name: {"retail": records.entry(share, noise, margin)}}})
    published = records.as_declared(cfg, "windows/same-page", name, retail_ms)
    arms = {"retail": {name: retail_ms}, "published": {name: published}, "candidate": {name: retail_ms + longer}}
    assert records.red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


def test_the_longer_gap_the_published_version_has_on_the_same_page_under_windows_is_green(tmp_path, monkeypatch):
    cfg = records.declared("windows/same-page", "longest_gap")
    arms = {"retail": {"longest_gap": 120.0}, "published": {"longest_gap": 140.0}, "candidate": {"longest_gap": 140.0}}      # a sixth and 20 ms longer than retail on both
    assert not records.red_of(tmp_path, monkeypatch, cfg, lambda machine: arms)


#: (median of retail, mean of the middle half of ours minus retail) of the longest gap in ms, of 28 Windows jobs of a new page, one machine each, of the engines 78 and 79: the 24 of run
#: 51614764635 and that arm of the gates 51698951448, 51717192889, 51720888204 and 51726938765.
GAP_NEW_PAGE_WIN = [(11, 3.65), (10, 4.2), (15, 7.55), (14, 12.75), (12, 3.95), (11.5, 4.25), (14, 9.75), (11, 1.4), (14.5, 9.5), (11, 3.35), (14, 6.45), (14, 11.25), (11, 3.55), (12, 4.1),
                    (15, 8.45), (15, 14.1), (14, 6.6), (15, 11.3), (10.5, 2.45), (13, 9.3), (10, 3.7), (11, 4.5), (15, 4.35), (14, 6.6), (9, 2.25), (10.5, 3.1), (15, 6.85), (11, -0.15)]


def test_the_gap_of_each_machine_of_a_new_page_under_windows_is_green(tmp_path, monkeypatch):
    """Each machine in turn as every one of the first look, those of the second the ones after it: the noise and the margin of the repo, around the mean of these 28."""
    ratios = [(retail + longer) / retail for retail, longer in GAP_NEW_PAGE_WIN]
    cfg = records.declared("windows/new-page", "longest_gap")
    references = cfg["cases"]["windows/new-page"]["longest_gap"]
    del references["published"]
    references["retail"]["share"] = statistics.fmean(ratios)
    red = []
    for first, ratio in enumerate(ratios):
        def arms(machine, first=first):
            read = ratios[first] if machine <= cfg["copies"] else ratios[(first + machine - cfg["copies"]) % len(ratios)]
            published = records.as_declared(cfg, "windows/new-page", "longest_gap", 100.0)
            return {"retail": {"longest_gap": 100.0}, "published": {"longest_gap": published}, "candidate": {"longest_gap": 100.0 * read}}
        if records.red_of(tmp_path / str(first), monkeypatch, cfg, arms):
            red.append((first, ratio))
    assert red == []

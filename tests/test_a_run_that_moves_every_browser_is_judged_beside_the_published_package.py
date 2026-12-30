"""A run where every browser moved together is judged beside the published package (``scripts/ci_two_looks.py``), on the numbers of the run that was red for it.

In a file of its own, on what the helpers of the judge have always given: the registry proves it red on the code before the fix, where the helpers are the old ones.
"""
from __future__ import annotations

import pytest
from _two_looks_records import asked, declared, red_of

pytestmark = pytest.mark.unit

#: windows/new-page of run 51966532299 (2026-12-26), red there on a branch that changes no line of the product: on each of its 13 machines the mean of the middle half of the 30 loads of retail,
#: of the published package 79.67.0, of the candidate and (second look) of the published package again, each dom_content_loaded, load and longest_gap in ms. long_tasks read 0 everywhere.
RUN_51966532299 = (
    ((40.812, 50.875, 15.125), (46.25, 60.438, 20.938), (45.188, 60.312, 20.562)),
    ((27.938, 35.0, 10.562), (29.75, 38.562, 11.375), (30.562, 38.562, 11.0)),
    ((41.812, 52.625, 15.5), (46.188, 62.5, 20.875), (46.25, 61.938, 20.5)),
    ((44.5, 54.688, 14.562), (47.312, 62.312, 20.812), (45.812, 60.188, 20.188), (47.25, 62.312, 21.125)),
    ((26.562, 33.0, 10.75), (30.312, 38.812, 11.5), (29.812, 37.312, 10.875), (28.438, 36.188, 11.688)),
    ((41.875, 53.062, 14.812), (45.688, 60.375, 20.125), (45.5, 60.125, 20.125), (46.875, 61.188, 20.938)),
    ((32.875, 41.5, 12.062), (35.562, 45.375, 14.5), (35.75, 45.438, 13.625), (34.125, 44.625, 13.25)),
    ((45.188, 56.5, 15.5), (45.375, 60.0, 20.75), (45.25, 60.0, 20.062), (45.0, 59.375, 19.625)),
    ((40.688, 52.438, 16.188), (47.125, 62.688, 20.375), (44.938, 59.938, 19.812), (45.312, 60.688, 21.188)),
    ((31.625, 40.0, 11.688), (34.812, 44.938, 13.688), (34.625, 44.812, 13.375), (34.0, 43.625, 14.0)),
    ((44.375, 56.375, 15.5), (44.938, 59.188, 19.812), (47.062, 61.5, 20.312), (45.875, 60.188, 20.562)),
    ((42.188, 54.062, 15.625), (45.25, 59.625, 18.688), (44.875, 58.812, 18.188), (46.25, 61.5, 20.625)),
    ((32.375, 41.375, 12.188), (36.688, 47.0, 14.562), (36.75, 46.875, 14.938), (35.938, 45.938, 14.438)),
)


@pytest.mark.parametrize("longer, first_look_times, all_times, second, red", [(1, 1.0, 1.0, False, False), (1, 1.09, 1.0, True, False), (5, 1.0, 1.15, True, True), (5, 1.0, 0.85, True, True)],
                         ids=["as-read", "the-first-look-in-doubt", "a-candidate-slower-past-the-margin", "a-candidate-faster-past-the-margin"])
def test_the_run_that_was_red_on_the_shift_of_the_run_is_judged_beside_the_published_package(tmp_path, monkeypatch, capsys, longer, first_look_times, all_times, second, red):
    # ``longer``: the pages of that run take about 40 ms, where a tenth is under 10 ms; the two cases that are red read every time of it that many times as long
    cfg = dict(declared("windows/new-page", "dom_content_loaded", "load", "longest_gap", "long_tasks"), copies=3, more=10)     # what that run read, on the machines of that day: 3, then 10 more
    # the shares and the margins of that day, so that a later number of main does not move this run
    for name, share, margin in (("dom_content_loaded", 1.167, 0.05), ("load", 1.203, 0.07), ("longest_gap", 1.249, 0.14)):
        cfg["cases"]["windows/new-page"][name]["retail"].update(share=share, fixed=0, margin=margin)
        cfg["cases"]["windows/new-page"][name]["published"]["margin"] = margin

    def arms(machine):
        out = {browser: dict(zip(("dom_content_loaded", "load", "longest_gap"), (longer * value for value in values)), long_tasks=0)
               for browser, values in zip(("retail", "published", "candidate", "published_bis"), RUN_51966532299[machine - 1])}
        out["candidate"]["dom_content_loaded"] *= all_times * (first_look_times if machine <= 3 else 1.0)
        return out

    assert red_of(tmp_path, monkeypatch, cfg, arms) == red
    said = capsys.readouterr().out
    assert (": doubt\n" in said) == second                                                            # what the first look puts in doubt
    # as read nothing is in doubt: the three machines of the first look are still too few to say that the candidate is equal to retail, and only for that the second look is taken
    assert asked(tmp_path / "output")
    assert second or "against retail: the first look cannot say whether it is equal" in said
    assert ("windows/new-page dom_content_loaded against retail: red" in said) == red

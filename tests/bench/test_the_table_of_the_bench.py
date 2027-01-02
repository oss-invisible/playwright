"""The table of the bench. Made-up trials say what each word, verdict and red is. A real record (`real.json.xz`: Windows,
four scenes, the retail browser only, and its trials stand for the three arms) mutated one field at a time says that
nothing of it is left uncompared but what `CLOSED` names. What is public of a run says green or red and counts."""
from __future__ import annotations

import collections
import contextlib
import importlib.util
import json
import lzma
import random
import re
import sys
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
pytestmark = pytest.mark.unit


def _load(name="compare"):
    spec = importlib.util.spec_from_file_location("bench_" + name, HERE / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compare = _load()
SCENE = types.SimpleNamespace(READ=[], HEAR=["pointerdown", "click"], MUST=["click"], BREAK="", TRIALS=8)
EACH = SCENE.TRIALS * 3  # the trials of one browser on the three machines of a system
ARMS = json.loads((HERE / "arms.json").read_text("utf-8"))["arms"]
BACK = {"name": "back", "kind": "ours", "hand": "client", "table": False}
ONE, TWO = "/scene/a", "/scene/a?step"
ROW = "request GET %s - #1" % TWO


def _trials(arm, count=EACH, requests=(ONE,), error=None, hold=90, headers=(), **event):
    """``count`` trials of a press and a click. A value of ``event`` that is a list is taken in turn."""
    out = []
    for number in range(count):
        one = {name: value[number % len(value)] if isinstance(value, list) else value for name, value in event.items()}
        events = [{"type": kind, "target": "#go", "at": at, "now": at + 1, "n": n, "inner": "1200x700", "reads": [], **one}
                  for n, (kind, at) in enumerate((("pointerdown", 1000.0), ("click", 1000.0 + hold)))]
        asked = [{"method": "GET", "path": path, "at": 950.0 + place, "headers": [["Host", "x"], *headers]}
                 for place, path in enumerate(requests)]
        out.append({"arm": arm, "block": number % 2, "error": error, "t0": 900.0, "t1": 5000.0,
                    "events": None if error else events, "requests": asked})
    return out


def _compare(vero=None, today=None, form=None, more=(), module=SCENE):
    trials = [*(vero or _trials("vero")), *(today or _trials("today")), *(form or _trials("form")), *more]
    return compare.compare(module, trials, {"arms": [*ARMS, BACK] if more else ARMS})


@pytest.mark.parametrize("vero, before, after, word", [
    (1, 1, 2, "NEW"), (1, 2, 1, "gone"), (1, 2, 2, "there already"), (1, 2, 3, "changed"),
    (1, [2, 1], [2, 1, 1], "unresolved"), (1, 1, 1, None), (None, None, "#a", "NEW"), (None, "#a", "#a", "there already")])
def test_the_words_of_a_row_and_no_value_is_a_value(vero, before, after, word):
    rows = _compare(_trials("vero", detail=vero), _trials("today", detail=before), _trials("form", detail=after))[0]
    assert [row[-1] for row in rows if row[0] == "click@#go #1: detail"] == ([word] if word else [])


@pytest.mark.parametrize("states, verdict", [
    ({"a": ["gone", "gone"]}, "PROVED"), ({"a": ["there already"]}, "DENIED"), ({"a": []}, "NOT SEEN"),
    ({"a": ["unresolved"]}, "NOT SEEN"), ({"a": ["gone"], "b": []}, "PARTLY"),
    ({"a": ["gone"], "b": ["there already"]}, "PARTLY")])
def test_the_verdicts_on_rows_named_one_by_one(states, verdict):
    assert compare.judge(states) == verdict


@pytest.mark.parametrize("ask, form, back, red", [
    ("cause", [ONE], None, None),
    ("cause", [ONE, TWO], None, "the cause: CAUSE DENIED"),
    ("back", [ONE], [ONE, TWO], None),
    ("back", [ONE], [ONE], "someone else removed it"),
    ("back", [ONE, TWO], [ONE, TWO], "the proof the other way round: DENIED")])
def test_what_is_taken_away_is_proved_by_the_rows_named(ask, form, back, red):
    seen = _compare(today=_trials("today", requests=[ONE, TWO]), form=_trials("form", requests=form),
                    more=_trials("back", requests=back or [ONE]))[4]
    question = {"ask": ask, "rows": ["a: " + ROW], "needed": ["today", "form"], "arms": ["back", "form"]}
    chosen = {"arms": [*ARMS, BACK], "questions": [question]}
    reds = compare.answers(chosen, {("linux", "a"): seen})[1]
    assert any(red in text for text in reds) if red else not reds
    assert "were not measured: a" in compare.answers(chosen, {})[1][0]


def test_a_thing_one_browser_does_not_have_is_one_row_of_its_own():
    for there, ours, word in (((ONE, TWO), (ONE,), "there already"), ((ONE,), (ONE, TWO), "there already")):
        rows = _compare(*(_trials(arm, requests=asked) for arm, asked in
                          (("vero", there), ("today", ours), ("form", ours))))[0]
        assert [(row[0], row[-1]) for row in rows] == [(ROW, word)]
    silent = [_trials(arm) for arm in ("today", "form")]
    for trial in silent[0] + silent[1]:
        del trial["events"][0]
    assert [row[0] for row in _compare(None, *silent)[0] if row[0].startswith("pointerdown")] == ["pointerdown@#go #1"]
    # what the form does not have is never gone: the fields of a thing are compared in the trials that have it
    rows = _compare(*(_trials(arm, requests=[TWO], headers=[["Priority", u]]) for arm, u in
                      (("vero", "u=0"), ("today", "u=4"))), _trials("form", requests=[]))[0]
    assert {row[0]: row[-1] for row in rows if ROW in row[0]} == {ROW: "NEW", ROW + ": header Priority": "unresolved"}


def test_an_event_a_millisecond_either_side_of_the_press_is_not_a_time_or_a_lateness():
    def over(arm, at):
        trials = _trials(arm)
        for number, trial in enumerate(trials):
            trial["events"].insert(0, dict(trial["events"][0], type="mouseover", at=at[number % len(at)], now=999.0, n=-1))
        return trials

    rows = _compare(over("vero", [999.0, 999.0, 1001.0, 1001.0]), over("today", [999.0]), over("form", [999.0]))[0]
    assert not [row[0] for row in rows if "mouseover" in row[0]]


def test_a_movement_is_compared_with_the_step_it_made_not_with_the_path():
    def path(arm, xs, off=0):
        trials = _trials(arm)
        for trial in trials:
            trial["events"][:0] = [
                {"type": "pointermove", "target": "#go", "at": 900.0 + n, "now": 901.0 + n, "n": n - 9, "reads": [],
                 "clientX": x, "clientY": 0, "screenX": 0, "screenY": 0, "movementY": 0,
                 "movementX": x - xs[max(n - 1, 0)] + (off if n else 0)} for n, x in enumerate(xs)]
        return trials

    def rows(xs, off=0):
        table = _compare(path("vero", [1, 5, 9]), path("today", [1, 2, 9]), path("form", xs, off))[0]
        return [row[0] for row in table if "movement" in row[0]]

    assert not rows([1, 3, 9]) and rows([1, 3, 9], off=1)


@pytest.mark.parametrize("lost, red", [(1, False), (2, True), (EACH - 1, True), (EACH, True)])
def test_trials_that_were_not_heard_are_red(lost, red):
    form = _trials("form", EACH - lost) + _trials("form", lost, error="TimeoutError: x")
    assert bool([text for text in _compare(form=form)[2] if "of form were not heard" in text]) is red


def test_the_reds_of_a_reference_that_measures_nothing():
    reds = _compare(_trials("vero", inner="1200x615"))[2]
    assert reds == ["the content of the window of vero is 1200x615, not 1200x700"]
    module = types.SimpleNamespace(**dict(vars(SCENE), MUST=["keyup"], READ=["x"]))
    trials = [_trials(arm, reads=[["throws TypeError"]]) for arm in ("vero", "today", "form")]
    for number, trial in enumerate(trials[0]):
        for event in trial["events"]:
            event.update(detail=1 + number % 2, print="h%d" % (number // 4))
    result = _compare(*trials, module=module)
    reds = "\n".join(result[2])
    for text in ("did not hear `keyup`", "differs from itself: click@#go #1: detail", "compares nothing",
                 "`x` threw in every trial"):
        assert text in reds
    assert result[5] == result[2]  # all of them are the scene's own: no form is needed to have them


@pytest.mark.parametrize("words, red", [
    ({"EXTRA": 1}, "names the bench does not know: EXTRA"), ({"MUST": ["keyup"]}, "MUST names events"),
    ({"PAGE": "<p>"}, "without <style>"), ({"TRIALS": 3}, "not a multiple")])
def test_a_scene_written_wrong_is_red(words, red):
    module = types.SimpleNamespace(**dict({"PAGE": "<style>", "HEAR": ["click"], "MUST": ["click"], "TRIALS": 8}, **words))
    with pytest.raises(AssertionError, match=red):
        compare.scenes.check("a", module)
    with pytest.raises(AssertionError, match="scenes that are not there: nothing"):
        compare.scenes.load(["nothing"])


def _write(records, name, trials):
    """The records of those trials of the scene ``name``."""
    records.mkdir(exist_ok=True)
    rows: dict = {"trials": [], "heard": [], "requests": []}
    for number, trial in enumerate(trials):
        key = "%s.%d" % (name, number)
        rows["trials"].append(dict({k: v for k, v in trial.items() if k not in ("events", "requests")},
                                   key=key, scene=name))
        rows["heard"].append({"key": key, "events": trial["events"] or []})
        rows["requests"] += [dict(request, key=key) for request in trial["requests"]]
    for one, lines in rows.items():
        (records / (one + ".jsonl")).write_text("".join(json.dumps(line) + "\n" for line in lines), "utf-8")


def _both(trials):
    return [dict(trial, os=system) for system in compare.scenes.SYSTEMS for trial in trials]


def _table(tmp_path, monkeypatch, trials, module=SCENE, hidden=None, **chosen):
    """``main`` on the records of those trials: its exit code and the page. ``hidden``: the trials of one hidden scene, or
    {name: trials} of more; ``chosen``: more of ``arms.json``."""
    secret = hidden if isinstance(hidden, dict) else {} if hidden is None else {"hidden-1": hidden}
    monkeypatch.setattr(compare.scenes, "load", lambda only=(), hidden=None: dict.fromkeys(secret if hidden else ["a"], module))
    for name in ("GITHUB_STEP_SUMMARY", "BENCH_PRIVATE", "BENCH_OUT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(compare, "HERE", tmp_path)
    (tmp_path / "arms.json").write_text(json.dumps({"arms": ARMS, "scenes": [], "notes": [], **chosen}), "utf-8")
    _write(tmp_path / "records", "a", trials)
    argv = ["compare.py", str(tmp_path / "records")]
    if secret:
        (tmp_path / "opened").mkdir(exist_ok=True)
        for name, found in secret.items():
            _write(tmp_path / "opened" / name, name, found)
        argv += [str(tmp_path / "opened"), str(tmp_path)]
    monkeypatch.setattr(sys, "argv", argv)
    return compare.main(), (tmp_path / "table.md").read_text("utf-8")


def _arms(**today):
    return _trials("vero") + _trials("today", **today) + _trials("form")


def test_a_system_with_no_data_is_red(tmp_path, monkeypatch):
    code, page = _table(tmp_path, monkeypatch, [dict(trial, os="windows") for trial in _arms()])
    assert code == 1
    assert "**RED** linux, a: %d trials of %d of vero were not heard" % (EACH, EACH) in page
    assert "**RED** windows" not in page


@pytest.mark.parametrize("hold, requests, missing", [
    (90, [ONE], ["time", "request"]), (150, [ONE], ["request"]), (90, [ONE, ONE], ["time"]), (150, [ONE, ONE], [])])
def test_a_broken_form_must_show_a_time_and_a_request(tmp_path, monkeypatch, hold, requests, missing):
    module = types.SimpleNamespace(**dict(vars(SCENE), BREAK="clicks"))
    trials = _arms() + _trials("broken", hold=hold, requests=requests, detail=3)
    code, page = _table(tmp_path, monkeypatch, _both(trials), module)
    for what in ("time", "request"):
        assert ("**RED** linux: no %s of a form broken on purpose was seen" % what in page) is (what in missing)
    assert code == bool(missing)


def test_only_counts_leave_of_a_hidden_scene(tmp_path, monkeypatch):
    code, page = _table(tmp_path, monkeypatch, _both(_arms()), hidden=_both(_arms(requests=[ONE, TWO])))
    for system in compare.scenes.SYSTEMS:
        assert "| hidden-1 | %s | 0 | 0 | 1 | 0 | 0 | 0 |" % system in page
    assert TWO not in page and "request GET" not in page
    assert code == 0


def _silent(arm, lost=EACH):
    return _trials(arm, EACH - lost) + _trials(arm, lost, error="TimeoutError: x")


#: A hidden scene that is wrong by itself: what the trials of the three arms of the table are.
BROKEN = {
    "the reference is silent": lambda: _silent("vero") + _trials("today") + _trials("form"),
    "the reference misses some trials": lambda: _silent("vero", 6) + _trials("today") + _trials("form"),
    "no arm reads the window": lambda: [t for arm in ("vero", "today", "form") for t in _trials(arm, inner=None)],
    "the reference differs from itself":
        lambda: _trials("vero", detail=[1, 2]) + _trials("today", detail=1) + _trials("form", detail=1)}


@pytest.mark.parametrize("what", sorted(BROKEN))
def test_a_hidden_scene_wrong_by_itself_is_to_repair_and_not_a_red(tmp_path, monkeypatch, what):
    found = {"hidden-1": _both(BROKEN[what]()), "hidden-2": _both(_arms())}
    code, page = _table(tmp_path, monkeypatch, _both(_arms()), hidden=found)
    assert code == 0 and "**RED**" not in page
    assert "Hidden scenes to repair, not measured: 1." in page
    hidden = json.loads((tmp_path / "verdict.json").read_text("utf-8"))["hidden"]
    assert (hidden["measured"], hidden["to_repair"]) == (1, 1)
    # alone, nothing hidden was measured: that is not green
    code, page = _table(tmp_path, monkeypatch, _both(_arms()), hidden={"hidden-1": found["hidden-1"]})
    assert code == 1 and "- **RED** no hidden scene measured" in page
    assert "- **RED** hidden scenes:" not in page


@pytest.mark.parametrize("trials", [
    _trials("vero") + _trials("today") + _silent("form"),
    _trials("vero") + _silent("today") + _trials("form"),
    _trials("vero") + _trials("today") + _trials("form", inner=None),
    _silent("vero", 6) + _trials("today") + _silent("form"),
    _silent("vero") + _trials("today", detail=1) + _trials("form", detail=2)],
    ids=["the form is silent", "today is silent", "the form does not read the window",
         "the form misses more than the reference", "the form differs and the reference is silent"])
def test_what_is_against_the_form_stays_a_red_of_a_hidden_scene(tmp_path, monkeypatch, trials):
    found = {"hidden-1": _both(trials), "hidden-2": _both(_arms())}
    code, page = _table(tmp_path, monkeypatch, _both(_arms()), hidden=found)
    assert code == 1 and "- **RED** hidden scenes: " in page


def test_whoever_writes_the_hidden_scenes_is_told_which_and_why(tmp_path):
    for name in ("zebra", "apple"):
        (tmp_path / (name + ".py")).write_text(
            "TRIALS = 8\nHEAR = MUST = ['click']\nPAGE = '<style>'\nREAD = []\n", "utf-8")
    (tmp_path / "opened").mkdir()
    for name, trials in (("hidden-1", _arms()), ("hidden-2", BROKEN["the reference is silent"]())):
        _write(tmp_path / "opened" / name, name, _both(trials))
    assert compare.to_repair(tmp_path / "opened", str(tmp_path), {"arms": ARMS}) == {"zebra.py": [
        "%s: %d trials of %d of vero were not heard" % (system, EACH, EACH) for system in compare.scenes.SYSTEMS]}


@pytest.mark.parametrize("hidden", [False, True])
def test_two_trials_under_one_key_are_too_many(tmp_path, monkeypatch, hidden):
    real = compare.records

    def twice(root):
        if (root.name == "opened") != hidden:
            return real(root)
        _write(root / "again", "hidden-1" if hidden else "a", _both(_arms()))  # a second job under the same keys
        return real(root)

    monkeypatch.setattr(compare, "records", twice)
    code, page = _table(tmp_path, monkeypatch, _both(_arms()), hidden=_both(_arms()) if hidden else None)
    assert code == 1 and "- **RED** %d trials too many, under the key of another" % (6 * EACH) in page


def test_of_the_hidden_scenes_only_the_names_asked_for_are_loaded(tmp_path):
    for name in ("apple", "zebra"):
        (tmp_path / (name + ".py")).write_text("TRIALS = 2\nHEAR = MUST = []\nPAGE = '<style>'\n", "utf-8")
    assert list(compare.scenes.load(["hidden-2"], hidden=str(tmp_path))) == ["hidden-2"]
    # the scenes a run asks for by name are those of the bench: the hidden ones are all measured
    assert list(compare.scenes.load(["key_letter"], hidden=str(tmp_path))) == ["hidden-1", "hidden-2"]


def test_what_a_trial_leaves_open_is_closed_once_the_page_has_handed_over(tmp_path, monkeypatch):
    browser = _load("browser")
    from _module_time import own_time  # tests/, which browser.py puts on the path

    own_time(monkeypatch, browser, sleep=lambda seconds: None)
    said: list = []

    class Gestures:
        stuck = False

        def rest(self):
            said.append("rest")

        def goto(self, url):
            said.append(url.split("/")[3])

        def release(self):
            if self.stuck:
                raise RuntimeError("x")

        def close_others(self):
            said.append("close")

    plan = {"records": str(tmp_path), "port": 1, "os": "linux", "arm": "vero", "machine": "1", "block": 0, "layout": "us"}
    module = types.SimpleNamespace(POINTS={}, STEPS=[], TRIALS=4)
    browser.trials(Gestures(), plan, {"a": module})
    assert [one.split("?")[0] for one in said] == ["rest", "scene", "end", "close"] * 2
    said.clear()
    Gestures.stuck = True  # the page that cannot be left does not keep the others open
    browser.trials(Gestures(), plan, {"a": module})
    assert [one.split("?")[0] for one in said] == ["rest", "scene", "close"] * 2


@pytest.mark.parametrize("extra", [[], ["tab", "window"]])
def test_every_other_tab_and_window_is_closed_in_every_browser(extra):
    browser = _load("browser")
    said: list = []

    def call(context, command, params):
        said.append((command.split(":")[1], params.get("handle")))
        return ["first", *extra]

    retail = object.__new__(browser.Retail)
    retail.session, retail.first = types.SimpleNamespace(call=call), "first"
    retail.close_others()
    closed = [step for handle in extra for step in (("SwitchToWindow", handle), ("CloseWindow", None))]
    assert said == [("GetWindowHandles", None), *closed, *([("SwitchToWindow", "first")] if extra else [])]

    said.clear()
    page = types.SimpleNamespace(bring_to_front=lambda: said.append("front"))
    others = [types.SimpleNamespace(close=lambda name=name: said.append(name)) for name in extra]
    page.context = types.SimpleNamespace(pages=[page, *others])
    browser.Ours(page).close_others()
    assert said == ([*extra, "front"] if extra else [])


def test_hidden_scenes_asked_and_not_measured_are_red(tmp_path, monkeypatch):
    code, page = _table(tmp_path, monkeypatch, _both(_arms()), hidden_sha="0" * 40)
    assert code == 1
    assert "**RED** hidden scenes asked and not measured" in page


def test_an_error_on_the_hidden_scenes_leaves_only_its_type(tmp_path, monkeypatch):
    def broken(root):
        raise ValueError("words of a hidden page")

    monkeypatch.setattr(compare, "records", broken)
    page, reds = compare.hidden_counts(tmp_path, str(tmp_path), {"arms": ARMS})[:2]
    assert reds == 1
    assert "could not be compared (ValueError)" in page[-1]
    assert "words" not in "\n".join(page)


def test_hidden_scenes_are_named_by_their_place_in_their_folder(tmp_path):
    for name in ("zebra", "apple"):
        (tmp_path / (name + ".py")).write_text(
            "TRIALS = 2\nHEAR = MUST = ['click']\nPAGE = '<style>'\nREAD = ['%s']\n" % name, "utf-8")
    loaded = compare.scenes.load(hidden=str(tmp_path))
    assert [(name, module.READ) for name, module in loaded.items()] == [("hidden-1", ["apple"]), ("hidden-2", ["zebra"])]


def test_sealed_files_open_with_the_same_key_and_no_other(tmp_path, capsys, monkeypatch):
    seal = _load("seal")
    for name, text in (("mine", b"one\ntwo\n"), ("checkout", b"one\r\ntwo\r\n"), ("other", b"three\n")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "key.py").write_bytes(text)
    records = tmp_path / "records"
    records.mkdir()
    said = {"trials.jsonl": b'{"scene": "zzscene"}\n', "bench.log": b"zzvalue\n", "table.md": b"NEW zzvalue\n"}
    for name, body in {**said, "crash.dmp": b"memory"}.items():
        (records / name).write_bytes(body)
    seal.seal(records, tmp_path / "sealed" / "one.sealed", tmp_path / "mine")
    assert b"zz" not in (tmp_path / "sealed" / "one.sealed").read_bytes()
    assert seal.open_sealed(tmp_path / "sealed", tmp_path / "opened", tmp_path / "checkout", "one*") == 1
    assert {path.name: path.read_bytes() for path in (tmp_path / "opened" / "0").iterdir()} == said
    monkeypatch.setattr(sys, "argv", ["seal.py", "open", str(tmp_path / "sealed"), str(tmp_path / "x"),
                                      str(tmp_path / "other")])
    assert seal.main() == 1
    assert capsys.readouterr().out.startswith("sealed files: ")


def test_nothing_of_what_is_found_is_printed_and_the_verdict_says_it(tmp_path, monkeypatch, capfd):
    """The log and the summary of a run are public: no word of the table, no verdict, no value and no name of a scene
    or of a row. The pages and the verdict, which leave sealed, have them."""
    question = {"ask": "cause", "rows": ["zzscene: click@#go #1: detail"], "needed": ["form", "today"]}
    (tmp_path / "private.json").write_text(json.dumps({"questions": [question], "form": {"core": "zzcore"}}), "utf-8")
    (tmp_path / "arms.json").write_text(json.dumps({"arms": ARMS, "scenes": [], "notes": []}), "utf-8")
    monkeypatch.setattr(compare.scenes, "load", lambda only=(), hidden=None: {"zzscene": SCENE})
    monkeypatch.setattr(compare, "HERE", tmp_path)
    monkeypatch.chdir(tmp_path)
    for name, value in (("BENCH_PRIVATE", tmp_path), ("BENCH_OUT", tmp_path / "out"),
                        ("GITHUB_STEP_SUMMARY", tmp_path / "summary.md")):
        monkeypatch.setenv(name, str(value))
    trials = [trial for arm, value in (("vero", "zzretail"), ("today", "zzretail"), ("form", "zzform"))
              for trial in _trials(arm, detail=value)]
    _write(tmp_path / "records", "zzscene", _both(trials))
    monkeypatch.setattr(sys, "argv", ["compare.py", str(tmp_path / "records")])
    code = compare.main()
    said = "".join(capfd.readouterr()) + (tmp_path / "summary.md").read_text("utf-8")
    secret = (*compare.COUNTED, "PROVED", "DENIED", "NOT SEEN", "PARTLY", "zzscene", "zzretail", "zzform", "detail", "click")
    assert not [word for word in secret if word in said]
    assert code == 1
    assert said.count("# Bench: red") == 2 and "trials heard: %d of %d" % (6 * EACH, 6 * EACH) in said
    assert "zzform" in (tmp_path / "out" / "table.md").read_text("utf-8")
    verdict = json.loads((tmp_path / "out" / "verdict.json").read_text("utf-8"))
    assert verdict["green"] is False and verdict["form"] == {"core": "zzcore"} and verdict["scenes"]["NEW"]
    assert verdict["hidden"] is None
    assert verdict["questions"] == [{"ask": "cause", "verdict": "PROVED", "removed_by_others": [], "rows": [
        {"scene": "zzscene", "row": "click@#go #1: detail", "verdict": "PROVED"}]}]

    def broken(root):
        raise ValueError("zzform")

    monkeypatch.setattr(compare, "records", broken)
    assert compare.main() == 1
    said = "".join(capfd.readouterr())
    assert "compare ended with ValueError" in said and "zzform" not in said
    assert "zzform" in (tmp_path / "out" / "compare.log").read_text("utf-8")


@pytest.mark.parametrize("before, after, code", [(1, 2, 1), (2, 3, 1), (2, 2, 0), (2, 1, 0)])
@pytest.mark.parametrize("hide", [False, True])
def test_a_row_the_form_brings_or_changes_is_red(tmp_path, monkeypatch, before, after, code, hide):
    found = _both(_trials("vero", detail=1) + _trials("today", detail=before) + _trials("form", detail=after))
    assert _table(tmp_path, monkeypatch, _both(_arms()) if hide else found, hidden=found if hide else None)[0] == code


@pytest.mark.parametrize("before, count, word", [(1, 14, "unresolved"), (1, 15, "NEW"), (3, 14, "unresolved"),
                                                 (3, 15, "changed")])
def test_a_row_is_red_only_past_what_one_run_gives_by_chance(tmp_path, monkeypatch, before, count, word):
    # 14 of 24 against none is p = 0.000016: enough for a word between two arms (NEAR), not for a red one
    found = _trials("vero", detail=1) + _trials("today", detail=before)
    found += _trials("form", detail=[2] * count + [before] * (EACH - count))
    assert [row[-1] for row in _compare(*(found[k * EACH:][:EACH] for k in range(3)))[0]
            if row[0] == "click@#go #1: detail"] == [word]
    code, page = _table(tmp_path, monkeypatch, _both(found))
    assert code == (word != "unresolved")
    assert "| 62%% | %d/%d/%d |" % (EACH, EACH, EACH) in page


def test_a_job_prints_counts_and_keeps_what_was_said(tmp_path, monkeypatch, capfd):
    run = _load("run")
    (tmp_path / "server.py").write_text("import time\nprint(1, flush=True)\ntime.sleep(60)\n", "utf-8")
    (tmp_path / "browser.py").write_text(
        "import sys\nprint('zzvalue', flush=True)\nsys.stderr.write('zzerror\\n')\nsys.exit(1)\n", "utf-8")
    (tmp_path / "arms.json").write_text(json.dumps({"arms": ARMS, "scenes": []}), "utf-8")
    monkeypatch.delenv("BENCH_PRIVATE", raising=False)
    monkeypatch.setattr(run, "HERE", tmp_path)
    monkeypatch.setattr(run, "window_manager", contextlib.nullcontext)
    monkeypatch.setattr(run.scenes, "load", lambda only=(), hidden=None: {"zzscene": SCENE})
    assert run.measure(tmp_path / "records", "linux", "1", 1, 1) == 1
    out, err = capfd.readouterr()
    assert re.fullmatch(r"blocks run: (\d+), failed: \1\n", out) and not err
    log = (tmp_path / "records" / "bench.log").read_text("utf-8")
    assert all(word in log for word in ("zzscene", "zzvalue", "zzerror"))
    failed = (tmp_path / "records" / "blocks.jsonl").read_text("utf-8").splitlines()
    assert "blocks run: %d," % len(failed) in out

    def broken(only=(), hidden=None):
        raise AssertionError("zzscene")

    monkeypatch.setattr(run.scenes, "load", broken)
    assert run.measure(tmp_path / "again", "linux", "1", 1, 1) == 1
    assert "".join(capfd.readouterr()) == "blocks run: 0, failed: 1\n"
    assert "zzscene" in (tmp_path / "again" / "bench.log").read_text("utf-8")


#: A place of a job that holds what is not public: what the bench reads and finds, the key, the files of the arms.
PRIVATE = re.compile(r"RUNNER_TEMP|_temp\b|\bTE?MP(?:DIR)?\b|BENCH_(?:PRIVATE|OUT|HIDDEN)|\ballowed\b|\bjob\.log|\bout\b|\$\{?hidden\b|seal-key|"
                     r"bench-(?:data|seal|hidden)|measured|opened|records|sealed")
#: Every line of a step of bench.yml that names one, in order. Each was read: it moves, removes, measures into a file or
#: seals, and what it prints is a count or the end of a step. A new one, or one changed, is read before it goes here.
TOUCHES = r"""
mv bench-data/probe-data/bench "$RUNNER_TEMP/files"
mv bench-data/probe-data/bench-seal "$RUNNER_TEMP/seal-key"
echo "BENCH_PRIVATE=$RUNNER_TEMP/seal-key" >> "$GITHUB_ENV"
rm -rf bench-data
if [ -d bench-hidden ]; then
mv bench-hidden/probe-data/bench-hidden "$RUNNER_TEMP/hidden-scenes"
rm -rf bench-hidden
allowed='^[a-z]+: (count ok|count differs|not applied \([A-Za-z]+\))\r?$'
python tests/bench/install.py engine "$RUNNER_TEMP/copies" "$RUNNER_TEMP/files" > "$RUNNER_TEMP/copies.out" 2>&1
rm -rf "$RUNNER_TEMP/files" engine art
grep -E "$allowed" "$RUNNER_TEMP/copies.out" || true
echo "other lines held back: $(grep -cvE "$allowed" "$RUNNER_TEMP/copies.out" || true)"
python -m invisible_core.testing.tracking "$RUNNER_TEMP/tracking-key" >> "$GITHUB_ENV"
exe="$RUNNER_TEMP/copies/$arm/firefox"
seal="$RUNNER_TEMP/$arm.seal.json"
python -m venv --system-site-packages "$RUNNER_TEMP/$arm-env"
if [ "$RUNNER_OS" = Windows ]; then py="$(cygpath -w "$RUNNER_TEMP/$arm-env/Scripts/python.exe")"; else py="$RUNNER_TEMP/$arm-env/bin/python"; fi
out="$RUNNER_TEMP/measured/normal"
mkdir -p "$out"
cmd=(python tests/bench/run.py measure "$out" "$SYSTEM" "$MACHINE" "$JOB" 5)
"${cmd[@]}" > "$out/job.log" 2>&1
echo "measured: exit $code"
hidden="$RUNNER_TEMP/hidden-scenes"
out="$RUNNER_TEMP/measured/hidden"
mkdir -p "$out"
if [ "$RUNNER_OS" = Windows ]; then hidden="$(cygpath -w "$hidden")"; out="$(cygpath -w "$out")"; fi
export BENCH_HIDDEN="$hidden"
cmd=(python tests/bench/run.py measure "$out" "$SYSTEM" "$MACHINE" "$JOB" 5)
"${cmd[@]}" > "$out/job.log" 2>&1
echo "hidden scenes measured: exit $code"
[ -d "$RUNNER_TEMP/measured/$part" ] || continue
python tests/bench/seal.py seal "$RUNNER_TEMP/measured/$part" "$RUNNER_TEMP/sealed/$part-$LEG.sealed" "$RUNNER_TEMP/seal-key" || code=1
rm -rf "$RUNNER_TEMP/measured"
mv bench-seal/probe-data/bench-seal "$RUNNER_TEMP/seal-key"
rm -rf bench-seal
export BENCH_PRIVATE="$RUNNER_TEMP/seal-key"
python tests/bench/seal.py open records "$RUNNER_TEMP/opened/normal" "$BENCH_PRIVATE" "normal-*.sealed" || true
mv bench-hidden/probe-data/bench-hidden "$RUNNER_TEMP/hidden-scenes"
rm -rf bench-hidden
python tests/bench/seal.py open records "$RUNNER_TEMP/opened/hidden" "$BENCH_PRIVATE" "hidden-*.sealed" || true
more=("$RUNNER_TEMP/opened/hidden" "$RUNNER_TEMP/hidden-scenes")
export BENCH_OUT="$RUNNER_TEMP/out"
python tests/bench/compare.py "$RUNNER_TEMP/opened/normal" "${more[@]}" || code=$?
python tests/bench/seal.py seal "$RUNNER_TEMP/out" "$RUNNER_TEMP/sealed/table.sealed" "$BENCH_PRIVATE"
""".strip().splitlines()


def test_only_sealed_files_leave_the_workflow():
    text = (HERE.parents[1] / ".github" / "workflows" / "bench.yml").read_text("utf-8")
    uploads = [step for step in re.split(r"\n      - ", text) if "actions/upload-artifact@" in step]
    # the sealed folder without the dumps and nothing else: the line after the three entries is already the next key
    only = ("\n          path: |\n            ${{ runner.temp }}/sealed\n            !${{ runner.temp }}/sealed/**/*.dmp\n"
            "            !${{ runner.temp }}/sealed/**/*.mdmp\n          if-no-files-found:")
    assert len(uploads) == 2 and all(only in step for step in uploads)
    assert set(re.findall(r"tests/bench/(\w+\.py) ", text)) == {"run.py", "install.py", "seal.py", "compare.py"}
    # what a measurement prints goes into a file of the records, and no page of the table is printed
    measured = re.findall(r'^ +"\$\{cmd\[@\]\}".*$', text, re.M)
    assert len(measured) == text.count("run.py measure") == 2
    assert all(line.endswith('> "$out/job.log" 2>&1') for line in measured)
    assert not re.search(r"(table|details|public)\.md|verdict\.json", text)
    # the run blocks of every step, a continued line joined: a line that names what is private is one of TOUCHES, and
    # no step traces its commands
    steps = re.findall(r"^        run: (\|\n(?:(?:          .*)?\n)+|.+\n)", re.sub(r" \\\n +", " ", text), re.M)
    assert len(steps) == len(re.findall(r"^\s*(?:- )?run:", text, re.M))
    lines = [line.strip() for step in steps for line in step.splitlines() if line.strip() not in ("", "|")]
    assert [line for line in lines if not line.startswith("#") and PRIVATE.search(line)] == TOUCHES
    assert not [line for line in lines if re.search(r"^set\b.*(-\w*x|xtrace)", line)]


def test_the_sealing_says_the_type_of_an_error_and_nothing_else(tmp_path, monkeypatch, capsys):
    seal = _load("seal")
    monkeypatch.setattr(sys, "argv", ["seal.py", "seal", str(tmp_path), str(tmp_path / "a.sealed"), str(tmp_path / "no")])
    assert seal.main() == 1
    assert "".join(capsys.readouterr()) == "sealed files: FileNotFoundError\n"


def test_a_browser_that_did_not_launch_is_red(tmp_path, monkeypatch):
    lost = tmp_path / "records" / "lost"
    lost.mkdir(parents=True)
    (lost / "blocks.jsonl").write_text('"block 0 form normal"\n', "utf-8")
    code, page = _table(tmp_path, monkeypatch, _both(_arms()))
    assert code == 1 and "- **RED** 1 launches of a browser failed (bench.log)" in page


def test_an_arm_out_of_the_table_runs_once_in_every_block():
    run, arms = _load("run"), [*ARMS, BACK]
    turns = list(run.launches({"a": types.SimpleNamespace(BREAK="")}, "1", arms))
    for block in range(compare.scenes.BLOCKS):
        assert sorted(arm["name"] for one, arm, _, _ in turns if one == block) == ["back", "form", "today", "vero"]


def test_the_workflow_measures_the_systems_and_machines_the_table_expects():
    text = (HERE.parents[1] / ".github" / "workflows" / "bench.yml").read_text("utf-8")
    assert "system: [%s]" % ", ".join(compare.scenes.SYSTEMS) in text
    assert "machine: %s" % list(range(1, compare.scenes.MACHINES + 1)) in text


def _places(module, trial):
    """{thing: (the list of the record it is in, its places there)}"""
    marked = dict(trial, events=[dict(e, place=i) for i, e in enumerate(trial["events"])],
                  requests=[dict(r, headers=r["headers"] + [["place", i]]) for i, r in enumerate(trial["requests"])])
    out, seen = {}, collections.Counter()
    for label, group in compare.things(marked, module.READ):
        seen[label] += 1
        out["%s #%d" % (label, seen[label])] = ("requests" if "request " in label else "events",
                                               [one.get("place", one.get("header place")) for one in group])
    return out


def _other(value):
    if isinstance(value, (bool, int, float)):
        return not value if isinstance(value, bool) else value + 1000
    return "?" if value is None else str(value) + "?"


def _mutated(trial, kind, places, what, reads):
    """The trial with one change in the thing at ``places`` of its ``kind``: a field, or the thing itself."""
    rows = [dict(row) for row in trial[kind]]
    if what == "removed":
        rows = [row for i, row in enumerate(rows) if i not in places]
    elif what == "added":  # the movements of a run all, so twice as many
        rows += [dict(rows[i]) for i in places]
    elif what in ("swapped", "repeated"):
        order = sorted(range(len(rows)), key=lambda i: (rows[i].get("now", rows[i]["at"]), rows[i].get("n", i)))
        here = order.index(places[0])
        if what == "repeated":  # the whole run of movements the thing is in, again after it
            first = last = here
            while first and rows[order[first - 1]]["type"] in compare.MOVES:
                first -= 1
            while last + 1 < len(order) and rows[order[last + 1]]["type"] in compare.MOVES:
                last += 1
            end = rows[order[last]]
            rows += [dict(rows[i], now=end["now"], at=rows[i]["at"] + end["now"] - rows[i]["now"], n=end["n"] + k / 1e4)
                     for k, i in enumerate(order[first:last + 1], 1)]
        else:  # with the neighbour that is something else
            near = next(i for i in order[here + 1:] + order[:here][::-1]
                        if [rows[i].get(k) for k in ("type", "target", "path")]
                        != [rows[places[0]].get(k) for k in ("type", "target", "path")])
            for name in ("now", "n") if kind == "events" else ("at",):
                rows[places[0]][name], rows[near][name] = rows[near][name], rows[places[0]][name]
    elif what == "late":  # all that comes after the scene: the bench leaves the page later
        for row in rows:
            if row["now"] > trial["t1"]:
                row.update(at=row["at"] + 1000, now=row["now"] + 1000)
    else:
        for i in places:
            row = rows[i]
            if what == "moved":
                row["headers"] = row["headers"][::-1]
            elif what in row:
                row[what] = _other(row[what])
            elif what.startswith("reads "):
                row["reads"] = [_other(v) if text == what[6:] else v for text, v in zip(reads, row["reads"])]
            else:
                row["headers"] = [[name, _other(v) if name == what else v] for name, v in row["headers"]]
    return dict(trial, **{kind: rows})


def _fields(module, kind, row):
    if kind == "requests":  # the key of a request is what joins it to its trial
        return {"method", "path", "at", *(name for name, _ in row["headers"])}
    # n only orders two events handed over in the same instant
    return {name for name in row if name not in ("n", "reads")} | {"reads " + text for text in module.READ}


def test_a_change_of_anything_in_a_real_record_is_a_row_or_is_closed():
    with lzma.open(HERE / "real.json.xz", "rt", encoding="utf-8") as stream:
        retail = json.load(stream)
    chosen = {"arms": [arm for arm in ARMS if arm.get("table", True)]}
    names = [arm["name"] for arm in chosen["arms"]]
    assert {trial["arm"] for trial in retail} == {names[0]}  # of our browsers the public file says nothing
    record = [dict(trial, arm=arm) for arm in names for trial in retail]
    modules = compare.scenes.load(sorted({trial["scene"] for trial in record}))
    intact, places, there = {}, {}, collections.defaultdict(list)
    for scene, module in modules.items():
        mine = [trial for trial in record if trial["scene"] == scene]
        rows, _, reds, _, seen, _ = compare.compare(module, mine, chosen)
        assert not reds and not {row[-1] for row in rows} & {"NEW", "gone", "changed"}, (scene, reds, rows)
        intact[scene] = [seen[name] for name in names]
        for arm in names:
            places[scene, arm] = [(trial, _places(module, trial)) for trial in mine if trial["arm"] == arm]
            count = collections.Counter(thing for _, things in places[scene, arm] for thing in things)
            for thing, n in sorted(count.items()):
                if 3 * n >= 2 * len(places[scene, arm]):
                    trial, things = next(pair for pair in places[scene, arm] if thing in pair[1])
                    kind, at = things[thing]
                    for what in _fields(module, kind, trial[kind][at[0]]):
                        there[arm, what].append((scene, thing))
                    for what in ("removed", "added", "swapped", "moved" if kind == "requests" else None,
                                 "late" if thing.startswith("end: ") else None,
                                 # two or more: one pair repeated also changes what a movement comes after
                                 "repeated" if len(things[thing][1]) > 1 and kind == "events" else None):
                        if what:
                            there[arm, what].append((scene, thing))
    draw = random.Random(1)
    print("seed 1, %d mutations" % len(there))
    closed = set()
    for (arm, what), where in sorted(there.items()):
        scene, thing = draw.choice(where)
        module, at = modules[scene], names.index(arm)
        trials = [_mutated(trial, things[thing][0], things[thing][1], what, module.READ) if thing in things else trial
                  for trial, things in places[scene, arm]]
        now = list(intact[scene])
        now[at] = compare.Seen(module, chosen["arms"][at], trials)
        silent = []
        for key in compare.keys_of(*now):
            if compare.column(now[at].trials, key) != compare.column(intact[scene][at].trials, key):
                word = compare.state(*now, key)
                if word and (at == 0 or word != compare.state(*intact[scene], key)):
                    break
                silent.append(((key[1] or "is there").split(" ")[0], key[0]))
        else:  # only the reference may be silent, and only for what the list of what is not compared names
            fields = {field for field, name in silent
                      if field in compare.CLOSED and (field != "at" or name.startswith(compare.OUTSIDE))}
            assert at == 0 and fields, (arm, what, scene, thing, silent[:5])
            closed |= fields
    assert closed == set(compare.CLOSED), "an entry of CLOSED that silences nothing goes"


def test_the_private_part_of_a_run_goes_on_arms_json_with_the_notes_of_both(tmp_path, monkeypatch):
    run = _load("run")  # the launcher of a run always writes "notes", an empty list when it has none
    (tmp_path / "private.json").write_text(json.dumps({"scenes": ["a"], "notes": ["two"]}), "utf-8")
    monkeypatch.setenv("BENCH_PRIVATE", str(tmp_path))
    assert run.scenes.with_private({"scenes": [], "notes": ["one"]}) == {"scenes": ["a"], "notes": ["one", "two"]}


@pytest.mark.parametrize("command", ["env", "ours"])
def test_reading_the_arms_says_the_type_of_an_error_and_nothing_else(command, tmp_path, monkeypatch, capsys):
    run = _load("run")
    monkeypatch.setattr(run, "arms", lambda: {}["zzname"])
    monkeypatch.setattr(sys, "argv", ["run.py", command])
    assert run.main() == 1
    assert "".join(capsys.readouterr()) == "arms: KeyError\n"

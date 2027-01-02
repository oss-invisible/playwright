"""What the browsers of the bench differ in, read from their records, and the answers to the questions of `arms.json`.

A trial is a set of facts, `(thing, field): value`, and `(thing, None)` says the thing is there. A thing is an event or a
request, named `phase: what #k` in the order it was handed over; the phase is `load:`, `approach:` (before the first
press), `end:` (after the last step) or nothing, and nothing is thrown away. Movements in a row of one type and target are
one thing. Every field has one rule, equality, and one test, `apart`; a field that is noise says so by itself when the
reference differs from itself. `CLOSED` is the one list of what is not compared, only between different hands. A row of the
table is named by three comparisons: reference with before, reference with after, before with after (`WORDS`). A word that
is red by itself (`AGAINST`) also needs before and after apart at `SURE`, and without that the row is `unresolved`: one rule
for every row, read from one run, because a red is never run again.

A hidden scene is written by somebody who cannot try it. What is wrong with it by itself (`faults`: the reference is
silent, no arm reads the window, the reference differs from itself) is not a red of the form: the scene is to repair, it is
counted apart, and it is not measured. A run where no hidden scene is measured is red. `to_repair` names them and says why,
to whoever writes them and to no file of a run.

    python tests/bench/compare.py <records> [<records of the hidden scenes> <folder of the hidden scenes>]

The folder ``BENCH_OUT`` (else the current one) gets the pages, with their values, and ``verdict.json``, which is what a tool reads: it leaves sealed
(``seal.py``). The log of a job is public, and gets only ``public.md``: green or red and three counts.
"""
from __future__ import annotations

import bisect
import collections
import contextlib
import functools
import json
import math
import os
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import scene as scenes  # noqa: E402

LOST = 1  # trials not heard, per arm, scene and system, before it is red
MOVES = ("pointermove", "mousemove")
PRESSES = ("pointerdown", "keydown")
TIMED = ("at", "lag")
OUTSIDE = ("load: ", "approach: ", "end: ")
CHANCE = 0.001  # against the reference
NEAR = 0.0001  # between the other arms, and the reference against itself
# between before and after, for a word of `AGAINST`. A table has thousands of rows, one test each and more than one cut a
# number: at NEAR, a run of one form against the same bytes was red in 40 shuffles of its labels out of 400; here in 2
SURE = 0.000006
AIM = "the hand aims at the centre of the element, our client at a point drawn inside it"
CLOSED = {"clientX": AIM, "clientY": AIM, "movementX": AIM, "movementY": AIM,
          "moves": "the hand takes twelve straight steps, the cursor of our client its own path",
          "at": "only in `load:`, `approach:` and `end:`: the waits of the bench say when the hand starts and when the "
                "page is left"}
UNRECORDED = ("`navigator.webdriver` true in the retail arm (Marionette); the state between two events that no `READ` of "
              "a scene reads; what is below HTTP; two facts together (each is compared alone); the C++ of the form, which "
              "runs on the engine already built")
# (before differs from the reference, after differs from it, before differs from after)
WORDS = {(False, True, True): "NEW", (True, False, True): "gone", (True, True, False): "there already",
         (True, True, True): "changed", (False, False, True): "changed",
         (True, False, False): "unresolved", (False, True, False): "unresolved"}
COUNTED = ("there already", "NEW", "gone", "changed", "unresolved")
AGAINST = ("NEW", "changed")  # a row of one of these words is red: the form differs where nothing said it would


def lines(root: Path, name: str):
    return (json.loads(line) for path in sorted(root.rglob(name)) for line in path.read_text("utf-8").splitlines())


def records(root: Path) -> tuple:
    """(every trial of every machine with the events its pages sent back and the requests of its key, the number of keys of
    the records that belong to no trial, and the number of trials whose key another one has: what two of them heard is
    mixed)."""
    heard, asked = collections.defaultdict(list), collections.defaultdict(list)
    for row in lines(root, "heard.jsonl"):
        heard[row["key"]] += row["events"]
    for row in lines(root, "requests.jsonl"):
        asked[row["key"]].append(row)
    trials = list(lines(root, "trials.jsonl"))
    for trial in trials:
        trial["events"] = None if trial["error"] else heard.get(trial["key"])
        trial["requests"] = asked.get(trial["key"], [])
    keys = {trial["key"] for trial in trials}
    return trials, len((set(heard) | set(asked)) - keys), len(trials) - len(keys)


def things(trial: dict, reads: list) -> list:
    """[(phase and label, [fields])] of one trial, in the order the page was handed the events."""
    events = sorted(trial["events"], key=lambda e: (e["now"], e["n"]))
    since, until = trial["t0"] - 100, trial["t1"]

    def phase(at: float, begun: bool) -> str:
        return "load: " if at < since else "end: " if at > until else "" if begun else "approach: "

    inside = [e for e in events if since <= e["now"] <= until]
    press = next((e for e in inside if e["type"] in PRESSES), None)
    zero = (press or inside[0])["at"] if inside else trial["t0"]
    out, before, run, at, begun = [], {}, {}, {}, press is None
    for event in events:
        begun = begun or event is press
        kind, target = event["type"], event["target"]
        label = phase(event["now"], begun) + "%s%s@%s" % (
            kind, "(%s)" % event.get("key") if kind.startswith("key") else "", target)
        document = target.startswith("frame:")
        one = {k: v for k, v in event.items() if k not in ("type", "target", "reads", "n", "now")}
        one.update(at=event["at"] - zero, lag=event["now"] - event["at"], after=before.get(document, "(start)"))
        one.update(("reads " + text, value) for text, value in zip(reads, event["reads"]))
        if kind in MOVES and "movementX" in event:
            # a movement is written as how far it is from the step between the two positions: the path is the hand's
            here = [event["client" + axis] + event["screen" + axis] for axis in "XY"]
            if (kind, document) in at:
                one.update(("movement" + a, event["movement" + a] - now + was)
                           for a, now, was in zip("XY", here, at[kind, document]))
            at[kind, document] = here
        before[document] = label.split(": ")[-1]
        if kind not in MOVES:
            run = {}
        elif label in run:
            run[label].append(one)
            continue
        run[label] = [one]
        out.append((label, run[label]))
    last = "(start)"
    for request in sorted(trial["requests"], key=lambda r: r["at"]):
        headers = request["headers"]
        label = "request %s %s %s" % (request["method"], request["path"], dict(headers).get("Sec-Fetch-Dest", "-"))
        one = {"at": request["at"] - zero, "after": last, "names": " ".join(name for name, _ in headers)}
        one.update(("header " + name, value) for name, value in headers)
        last = label
        out.append((phase(request["at"], True) + label, [one]))
    return out


def facts(module, trial: dict) -> dict:
    """{(thing, field): value} of one trial."""
    out, seen = {}, collections.Counter()
    for label, group in things(trial, module.READ):
        seen[label] += 1
        name = "%s #%d" % (label, seen[label])
        out[name, None] = "yes"
        move = label.split(": ")[-1].split("@")[0] in MOVES
        if move:
            out[name, "moves"] = float(len(group))
        for field in {field for one in group for field in one}:
            values = [one.get(field) for one in group]
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
                if any(v is not None for v in values):
                    out[name, field] = " ".join(sorted({str(v) for v in values}))
            elif move:
                out[name, field + " least"], out[name, field + " most"] = float(min(values)), float(max(values))
            else:
                out[name, field] = float(values[0])
    return out


@functools.lru_cache(None)
def fisher(a: int, n: int, b: int, m: int) -> float:
    """Two sided exact test of `a` of `n` against `b` of `m`."""
    def ways(x: int) -> int:
        return math.comb(a + b, x) * math.comb(n + m - a - b, n - x)

    every = (ways(x) for x in range(max(0, a + b - m), min(n, a + b) + 1))
    return sum(one for one in every if one <= ways(a)) / math.comb(n + m, n)


@functools.lru_cache(None)
def sees(trials: int, chance: float = CHANCE) -> float:
    """The smallest share of the trials of one arm that can be told from none of the other."""
    return next((k / trials for k in range(1, trials + 1) if fisher(k, trials, 0, trials) < chance), math.inf)


def apart(field: str, a: list, b: list, chance: float) -> bool:
    """Whether the two columns answer differently a question: "is it this value?" for every value but a time, and "is it
    over this number?" for the numbers, where the two columns at the middle of the two shares are also further apart
    than the margin (10 ms and 10% for a time, nothing for the rest)."""
    if not a or not b:
        return False
    timed = field is not None and field.split(" ")[0] in TIMED
    for p, q in ((a, b), (b, a)):
        others = collections.Counter(q)
        for value, k in collections.Counter(p).items():
            if timed and isinstance(value, float):
                continue
            if k / len(p) > others[value] / len(q) and fisher(k, len(p), others[value], len(q)) < chance:
                return True
        high, low = (sorted(v for v in side if isinstance(v, float)) for side in (p, q))
        for cut in set(high + low) if high and low else ():
            x, y = len(high) - bisect.bisect_right(high, cut), len(low) - bisect.bisect_right(low, cut)
            if x / len(high) > y / len(low) and fisher(x, len(high), y, len(low)) < chance:
                share = (x / len(high) + y / len(low)) / 2
                i, j = (side[len(side) - 1 - min(len(side) - 1, int(share * len(side)))] for side in (high, low))
                if i - j > (max(10, 0.1 * min(abs(i), abs(j))) if timed else 0):
                    return True
    return False


def column(trials: list, key: tuple, shape: bool = False) -> list:
    """The values of one fact: whether each trial has the thing, or the field in the trials that have it (None where they
    have no value). ``shape``: only whether a number is whole or has a fraction."""
    if key[1] is None:
        return ["yes" if key in one else "no" for one in trials]
    out = [one.get(key) for one in trials if (key[0], None) in one]
    return [("whole" if v == int(v) else "fraction") if shape and isinstance(v, float) else v for v in out]


class Seen:
    """The facts of the trials of one arm, and the hand that gave its gestures."""

    def __init__(self, module, arm: dict, trials: list):
        self.hand = arm["hand"]
        self.trials = [facts(module, t) for t in trials if t["arm"] == arm["name"] and t["events"] is not None]

    def differs(self, other: "Seen", key: tuple, chance: float) -> bool:
        name, field = key
        base = (field or "").split(" ")[0]
        shape = self.hand != other.hand and base in CLOSED and (base != "at" or name.startswith(OUTSIDE))
        return apart(None if shape else field, column(self.trials, key, shape), column(other.trials, key, shape), chance)


def keys_of(*many) -> list:
    return sorted(set().union(*(one for seen in many for one in seen.trials)), key=lambda k: (k[0], k[1] or ""))


def state(reference: Seen, before: Seen, after: Seen, key: tuple):
    """The word of one row, or None when the three are the same."""
    word = WORDS.get((before.differs(reference, key, CHANCE), after.differs(reference, key, CHANCE),
                      before.differs(after, key, NEAR)))
    return "unresolved" if word in AGAINST and not before.differs(after, key, SURE) else word


def row_name(key: tuple) -> str:
    return key[0] if key[1] is None else "%s: %s" % key


def cell(text: str) -> str:
    return str(text).replace("|", "\\|")


def show(values: list, legend: dict) -> str:
    """A column in one cell: the median and quartiles of numbers, or the most common values with their share."""
    if not values:
        return "no trial has the thing"
    numbers = sorted(v for v in values if isinstance(v, float))
    if len(numbers) == len(values):
        return "%g (%g-%g) n%d" % (*(numbers[k * len(numbers) // 4] for k in (2, 1, 3)), len(numbers))
    out = []
    for value, k in collections.Counter(values).most_common(3):
        text = "null" if value is None else str(value)
        if len(text) > 40:
            text = legend.setdefault(text, "L%d" % (len(legend) + 1))
        out.append("%s %d%%" % (text, round(100 * k / len(values))))
    return ", ".join(out)


def table(names: list, rows: list, legend: dict) -> list:
    short = [(name, text) for text, name in legend.items() if any(name in c for row in rows for c in row[1:-1])]
    return (["| what | %s | |" % " | ".join(names), "|---" * (len(names) + 2) + "|"]
            + ["| " + " | ".join(map(cell, row)) + " |" for row in rows] + [""] + ["- %s: `%s`" % it for it in short])


def table_arms(chosen: dict) -> list:
    """The three names of the table: the reference, before, after."""
    names = [arm["name"] for arm in chosen["arms"] if arm.get("table", True)]
    assert len(names) == 3 and names[0] == chosen["arms"][0]["name"], "the table wants the reference and two arms"
    return names


def faults(module, trials: list, chosen: dict, seen: dict) -> tuple:
    """(the reds of one scene and system that are not an answer to a question, those of them that are the scene's own). The
    scene's own would be there with no form at all: the reference is not heard, no arm reads the window, the reference
    differs from itself or has a field that compares nothing. An arm of ours silent where the reference speaks is not."""
    reds, own, names = [], [], table_arms(chosen)

    def of_the_scene(text: str) -> None:
        reds.append(text)
        own.append(text)

    expected = module.TRIALS * scenes.MACHINES
    lost = {arm["name"]: expected - len(seen[arm["name"]].trials) for arm in chosen["arms"]}
    unheard = lost[names[0]] if lost[names[0]] > LOST else 0  # the trials the reference itself is silent in
    for arm in chosen["arms"]:
        name = arm["name"]
        if lost[name] > LOST and (arm["kind"] != "broken" or getattr(module, "BREAK", "")):
            add = of_the_scene if name == names[0] or lost[name] - unheard <= LOST else reds.append
            add("%d trials of %d of %s were not heard" % (lost[name], expected, name))
    retail = [t for t in trials if t["arm"] == names[0] and t["events"] is not None]
    for event in module.MUST:
        missing = sum(1 for t in retail if event not in {e["type"] for e in t["events"]})
        if missing > 0.1 * len(retail):
            of_the_scene("the reference did not hear `%s` in %d trials of %d" % (event, missing, len(retail)))
    content = "%dx%d" % scenes.CONTENT
    views = {arm: {e.get("inner") for t in trials if t["arm"] == arm and t["events"] for e in t["events"]} - {None}
             for arm in names}
    for arm in names:
        if seen[arm].trials and views[arm] != {content}:
            add = reds.append if any(views.values()) else of_the_scene
            add("the content of the window of %s is %s, not %s"
                % (arm, " and ".join(sorted(views[arm])) or "not read", content))
    reference = seen[names[0]]
    blocks = [Seen(module, chosen["arms"][0], [t for t in retail if t["block"] == block])
              for block in range(scenes.BLOCKS)]
    noisy = [row_name(key) for key in keys_of(*blocks) if blocks[1].differs(blocks[0], key, NEAR)]
    if noisy:
        of_the_scene("the reference differs from itself: %s" % "; ".join(noisy[:6]))
    sparse, thrown = [], collections.defaultdict(set)
    for key in (key for key in keys_of(reference) if key[1] is not None):
        values = column(reference.trials, key)
        texts = collections.Counter(v for v in values if isinstance(v, str))
        if key[1].startswith("reads "):
            thrown[key[1]] |= {v.startswith("throws ") for v in texts}
        if (2 * len(values) >= len(reference.trials) and 2 * sum(texts.values()) > len(values)
                and max(texts.values()) < sees(len(values)) * len(values)):
            sparse.append(row_name(key))
    if sparse:
        of_the_scene("a field of the reference with no value common enough to be missed, so it compares nothing: %s"
                     % "; ".join(sparse[:6]))
    for field, did in sorted(thrown.items()):
        if did == {True}:
            of_the_scene("`%s` threw in every trial of the reference" % field[6:])
    return reds, own


def compare(module, trials: list, chosen: dict) -> tuple:
    """One system and scene: its rows (name, a cell for each arm of the table, word), the legend, the reds, what the form
    broken on purpose showed (family, rows, times, requests; or None), the facts of each arm and which of the reds are the
    scene's own (``faults``)."""
    seen = {arm["name"]: Seen(module, arm, trials) for arm in chosen["arms"]}
    three = [seen[name] for name in table_arms(chosen)]
    reds, own = faults(module, trials, chosen, seen)
    broken = next((arm["name"] for arm in chosen["arms"] if arm["kind"] == "broken"), None)
    control = None
    if broken and getattr(module, "BREAK", ""):
        counts = collections.Counter(
            "time" if (key[1] or "").split(" ")[0] in TIMED
            else "request" if key[0].split(": ")[-1].startswith("request ") else "other"
            for key in keys_of(three[1], seen[broken]) if seen[broken].differs(three[1], key, CHANCE))
        control = module.BREAK, counts["other"], counts["time"], counts["request"]
        if not counts["other"]:
            reds.append("the form broken on purpose (%s) was not seen" % module.BREAK)
            own.append(reds[-1])
    rows, legend = [], {}
    for key in keys_of(*three):
        word = state(*three, key)
        if word:
            rows.append((row_name(key), *(show(column(one.trials, key), legend) for one in three), word))
    return rows, legend, reds, control, seen, own


def judge(states: dict) -> str:
    """The verdict on rows named one by one: ``states`` is {row asked for: its words where it is there before}."""
    every = {word for words in states.values() for word in words}
    for word, verdict in (("gone", "PROVED"), ("there already", "DENIED")):
        if states and all(states.values()) and every == {word}:
            return verdict
    return "NOT SEEN" if every <= {"unresolved"} else "PARTLY"


def one_question(chosen: dict, measured: dict, asked: list, pair: list, title: str) -> tuple:
    """(verdict, {row asked for: its verdict}, lines of its table). A row asked for is "scene: row"; a row stands for its
    numbered and its fields."""
    states = {}
    for wanted in asked:
        scene, _, row = wanted.partition(": ")
        states[wanted] = words = []
        for seen in (seen for (system, name), seen in measured.items() if name == scene):
            three = [seen[arm] for arm in (table_arms(chosen)[0], *pair)]
            words += [state(*three, key) for key in keys_of(*three)
                      if (row_name(key) == row or row_name(key).startswith((row + ":", row + " #")))
                      and three[1].differs(three[0], key, CHANCE)]
    verdict = judge(states)
    page = ["", "%s `%s` to `%s`: **%s**" % (title, *pair, verdict), "", "| row asked for | words |", "|---|---|"]
    page += ["| %s | %s |" % (cell(wanted), ", ".join("%s %d" % item for item in collections.Counter(words).items())
                              or "nowhere different from the reference before") for wanted, words in states.items()]
    heard = [len(seen[pair[0]].trials) for seen in measured.values() if seen[pair[0]].trials]
    if verdict == "NOT SEEN" and heard:
        page.append("A share q of the trials needs about 20/q of them; with %d, q is at least %d%%."
                    % (min(heard), round(100 * sees(min(heard)))))
    return verdict, {wanted: judge({wanted: words}) for wanted, words in states.items()}, page


def cause(needed: str, enough: str) -> str:
    """The verdict of a cause from those of its two questions."""
    return ("PROVED" if (needed, enough) == ("PROVED", "PROVED") else needed if needed in ("DENIED", "NOT SEEN")
            else "PARTLY")


def answers(chosen: dict, measured: dict) -> tuple:
    """(lines of the answers, reds, what ``verdict.json`` says of each question) to the questions of the run.

    ``cause``: the rows are gone between the two arms of `needed` (with the thing and without it), and also between the
    two of `alone` (a text instead says why it does not apply). ``back``: the rows are gone from the arm without the
    product files of the piece to the form, and no row gone from before to the form was removed by someone else."""
    page, reds, found = [], [], []
    names = table_arms(chosen)
    for number, question in enumerate(chosen.get("questions", []), 1):
        asked, red = question["rows"], "- **RED** question %d" % number
        played = {wanted.partition(": ")[0] for wanted in asked}
        missing = sorted(played - {name for system, name in measured})
        kept, verdict, rows = [], "NOT SEEN", dict.fromkeys(asked, "NOT SEEN")
        if missing:
            reds.append("%s: scenes it names were not measured: %s" % (red, ", ".join(missing)))
        elif question["ask"] == "cause":
            needed, needed_rows, lines_of = one_question(chosen, measured, asked, question["needed"], "Is it needed?")
            page += lines_of
            alone = question.get("alone", "not applicable: not asked")
            enough, enough_rows, lines_of = (
                one_question(chosen, measured, asked, alone, "Is it enough by itself?") if isinstance(alone, list)
                else ("PROVED", dict.fromkeys(asked, "PROVED"), ["", "Is it enough by itself? %s" % alone]))
            verdict = cause(needed, enough)
            rows = {wanted: cause(needed_rows[wanted], enough_rows[wanted]) for wanted in asked}
            line = "CAUSE " + verdict if verdict in ("PROVED", "DENIED") else verdict
            page += lines_of + ["", "**Question %d: %s**" % (number, line)]
            if verdict != "PROVED":
                reds.append("%s, the cause: %s" % (red, line))
        else:
            without = question["arms"][0]
            verdict, rows, lines_of = one_question(chosen, measured, asked, question["arms"],
                                                   "The proof the other way round:")
            page += lines_of
            if verdict != "PROVED":
                reds.append("%s, the proof the other way round: %s" % (red, verdict))
            for (system, name), seen in measured.items():  # gone from before to after and not from `without` to after
                three = [seen[arm] for arm in names]
                kept += ["%s: %s: %s" % (system, name, row_name(key)) for key in keys_of(*three)
                         if name in played and state(*three, key) == "gone"
                         and state(three[0], seen[without], three[2], key) != "gone"]
            if kept:
                reds.append("%s: gone from `%s` to `%s` and not from `%s`, someone else removed it: %s"
                            % (red, names[1], names[2], without, cell("; ".join(kept[:6]))))
        found.append({"ask": question["ask"], "verdict": verdict, "removed_by_others": kept,
                      "rows": [{"scene": wanted.partition(": ")[0], "row": wanted.partition(": ")[2],
                                "verdict": rows[wanted]} for wanted in asked]})
    return page, reds, found


def heard_of(module, seen: dict, chosen: dict) -> tuple:
    """(trials heard, trials that were to be) of one system and scene, over every arm that runs it."""
    runs = [arm["name"] for arm in chosen["arms"] if arm["kind"] != "broken" or getattr(module, "BREAK", "")]
    return sum(len(seen[arm].trials) for arm in runs), module.TRIALS * scenes.MACHINES * len(runs)


def hidden_counts(records_folder: Path, scene_folder: str, chosen: dict) -> tuple:
    """The page of the hidden scenes, the number of their reds, what ``verdict.json`` counts of them, the trials heard and
    due, and the trials taken twice. Counts only: the page, the gestures and what was heard of them are private, sealed or
    not."""
    back = next((q["arms"][0] for q in chosen.get("questions", []) if q["ask"] == "back"), None)
    columns = list(COUNTED) + (["gone, and gone from `%s` too" % back] if back else [])
    page = ["", "## Hidden scenes (counts only)", "", "| scene | system | %s | RED |" % " | ".join(columns),
            "|---" * (len(columns) + 3) + "|"]
    reds, totals, heard, due, there, repair, twice = 0, collections.Counter(), 0, 0, set(), set(), 0
    try:
        everything, stray, twice = records(records_folder)
        reds += bool(stray)
        wanted = scenes.load(hidden=scene_folder)
        assert wanted, "no hidden scene"
        for name, module in wanted.items():
            for system in scenes.SYSTEMS:
                mine = [t for t in everything if t["os"] == system and t["scene"] == name]
                rows, _, red, _, seen, own = compare(module, mine, chosen)
                count = collections.Counter(row[-1] for row in rows)
                against = len(red) - len(own) + sum(bool(count[word]) for word in AGAINST)
                reds += against
                repair |= {name} if own else set()
                totals.update(count)
                got, wished = heard_of(module, seen, chosen)
                heard, due = heard + got, due + wished
                there |= {name} if got else set()
                numbers = [count[word] for word in COUNTED]
                if back:
                    three = [seen[arm] for arm in table_arms(chosen)]
                    numbers.append(sum(state(*three, key) == "gone"
                                       and state(three[0], seen[back], three[2], key) == "gone"
                                       for key in keys_of(*three)))
                page.append("| %s | %s | %s | %d |" % (name, system, " | ".join(map(str, numbers)), against))
        page += ["", "Hidden scenes to repair, not measured: %d." % len(repair)]
    except BaseException as error:  # noqa: BLE001  the message and the traceback can carry the text of a hidden scene
        reds += 1
        page.append("the hidden scenes could not be compared (%s)" % type(error).__name__)
    counts = {"measured": len(there - repair), "to_repair": len(repair), **{word: totals[word] for word in COUNTED}}
    return page, reds, counts, heard, due, twice


def to_repair(records_folder: Path, scene_folder: str, chosen: dict) -> dict:
    """{file of a hidden scene to repair: why, a line for each fault of a system}. The names and the words of a hidden
    scene are in it: for the terminal of whoever writes the scenes, never for a file of a run."""
    everything = records(records_folder)[0]
    out = {}
    # ``load`` names the hidden scenes in the order of their files
    for path, (name, module) in zip(sorted(Path(scene_folder).glob("*.py")), scenes.load(hidden=scene_folder).items()):
        why = ["%s: %s" % (system, text) for system in scenes.SYSTEMS
               for text in compare(module, [t for t in everything if t["os"] == system and t["scene"] == name], chosen)[5]]
        if why:
            out[path.name] = why
    return out


def judged(root: Path, out: Path, more: list) -> tuple:
    """Writes the pages and ``verdict.json`` in ``out``; returns the public page and whether the table is red."""
    chosen = scenes.with_private(json.loads((HERE / "arms.json").read_text("utf-8")))
    everything, stray, twice = records(root)
    names = table_arms(chosen)
    summary, news, details, controls, measured = [], [], [], [], {}
    reds = ["- **RED** %d keys of the records belong to no trial" % stray] if stray else []
    broke: dict = collections.defaultdict(collections.Counter)
    totals: collections.Counter = collections.Counter()
    linux = windowslike = few = got = due = 0
    there = set()
    for system in scenes.SYSTEMS:
        for name, module in scenes.load(chosen["scenes"]).items():
            mine, other = ([t for t in everything if t["os"] == one and t["scene"] == name]
                           for one in (system, "windows"))
            rows, legend, red, control, seen, _ = compare(module, mine, chosen)
            measured[system, name] = seen
            count = collections.Counter(row[-1] for row in rows)
            totals.update(count)
            heard = [len(seen[arm].trials) for arm in names]
            here, wished = heard_of(module, seen, chosen)
            got, due = got + here, due + wished
            there |= {name} if here else set()
            summary.append("| %s | %s | %s | %s | %s |" % (
                name, system, " | ".join(str(count[word]) for word in COUNTED),
                "%d%%" % round(100 * sees(min(heard), SURE)) if min(heard) else "-", "/".join(map(str, heard))))
            where = "%s, %s" % (system, name)
            if any(count[word] for word in AGAINST):
                reds.append("- **RED** %s: %s" % (where, ", ".join("%s %d" % (word, count[word]) for word in AGAINST)))
            details.append("## %s: %d differences" % (where, len(rows)))
            errors = collections.Counter("%s: %s" % (t["arm"], t["error"]) for t in mine if t["error"])
            details += ["- failed trials, %s (%d)" % (cell(text), n) for text, n in errors.most_common(5)]
            silent = set(module.HEAR) - {e["type"] for t in mine if t["events"] for e in t["events"]}
            if silent:
                details.append("- listened for and heard by no browser: %s" % ", ".join(sorted(silent)))
            had = [seen[arm] for arm in names if seen[arm].trials]
            rare = [key[0] for key in keys_of(*had) if key[1] is None and all(
                column(one.trials, key).count("yes") < sees(len(one.trials)) * len(one.trials) for one in had)]
            few += len(rare)
            if rare:
                details.append("- heard in too few trials to be compared: %s" % cell("; ".join(rare)))
            details += ([""] + table(names, rows, legend) if rows else []) + [""]
            reds += ["- **RED** %s: %s" % (where, cell(text)) for text in red]
            if errors:
                reds.append("- %s: %d trials failed (see details)" % (where, sum(errors.values())))
            if control:
                controls.append("%s %s %d rows, %d times, %d requests" % (control[0], system, *control[1:]))
                broke[system].update({"time": control[2], "request": control[3]})
            named = [row for row in rows if row[-1] in ("NEW", "gone", "changed")]
            if named:
                news += ["", "### " + where] + table(names, named[:12], legend)
            if system == "linux":
                # the convergence: the arm before, on Linux, cannot be told from the reference on Windows
                ours, retail = seen[names[1]], Seen(module, chosen["arms"][0], other)
                linux += len(rows)
                windowslike += sum(row_name(key) in {row[0] for row in rows} and not ours.differs(retail, key, CHANCE)
                                   for key in keys_of(ours, retail) if ours.trials and retail.trials)
    reds += ["- **RED** %s: no %s of a form broken on purpose was seen" % (system, what)
             for system, counts in sorted(broke.items()) for what in ("time", "request") if not counts[what]]
    asked, red, questions = answers(chosen, measured)
    reds += red
    hidden, of_hidden, failed_blocks = [], None, len(list(lines(root, "blocks.jsonl")))
    if more:
        hidden, count, of_hidden, here, wished, again = hidden_counts(Path(more[0]), more[1], chosen)
        got, due, twice = got + here, due + wished, twice + again
        failed_blocks += len(list(lines(Path(more[0]), "blocks.jsonl")))
        if count:
            reds.append("- **RED** hidden scenes: %d (the counts are below)" % count)
        if not of_hidden["measured"]:
            reds.append("- **RED** no hidden scene measured")
    elif chosen.get("hidden_sha"):
        reds.append("- **RED** hidden scenes asked and not measured")
    if twice:
        reds.append("- **RED** %d trials too many, under the key of another: what the two heard is mixed" % twice)
    if failed_blocks:
        reds.append("- **RED** %d launches of a browser failed (bench.log)" % failed_blocks)
    failed = any(line.startswith("- **RED**") for line in reds)
    page = ["# Bench: what differs from the retail browser", "",
            "**%s%s**" % (", ".join("%s %d" % (word, totals[word]) for word in COUNTED), ", with RED" if failed else ""),
            "", "Linux rows: %d; convergence to Windows (our Linux of today does what the retail browser of Windows "
            "does): %d; not: %d." % (linux, windowslike, linux - windowslike),
            "", "Not compared, only between different hands: %s." % "; ".join("`%s` (%s)" % it for it in CLOSED.items()),
            "", "Not recorded: %s; %d things heard in too few trials (named in details.md)." % (UNRECORDED, few), ""]
    page += ["A row is %s, and red, only with before and after apart at p < %g; short of that it is unresolved. `sees` is "
             "the smallest share of the trials that such a row needs." % (" or ".join(AGAINST), SURE), ""]
    page += ["- " + note for note in chosen["notes"]]
    page += ["", "Form broken on purpose, seen: %s." % ("; ".join(controls) or "not run"), ""]
    page += reds + asked + ["", "| scene | system | %s | sees | trials %s |" % (" | ".join(COUNTED), "/".join(names)),
                            "|---" * (len(COUNTED) + 4) + "|"] + summary + hidden + news
    (out / "table.md").write_text("\n".join(page) + "\n", encoding="utf-8")
    (out / "details.md").write_text("\n".join(details) + "\n", encoding="utf-8")
    verdict = {"run": {"id": os.environ.get("GITHUB_RUN_ID", ""), "sha": os.environ.get("GITHUB_SHA", "")},
               "form": chosen.get("form", {}), "engine_run": chosen.get("engine_run", ""), "green": not failed,
               "reds": reds, "questions": questions,
               "scenes": {"measured": len(there), **{word: totals[word] for word in COUNTED}}, "hidden": of_hidden}
    (out / "verdict.json").write_text(json.dumps(verdict, indent=1), encoding="utf-8")
    return ("# Bench: %s\n\nscenes measured: %d (hidden: %d)\ntrials heard: %d of %d\nblocks failed: %d\n"
            % ("red" if failed else "green", len(there), of_hidden["measured"] if of_hidden else 0, got, due,
               failed_blocks)), failed


def main() -> int:
    out = Path(os.environ.get("BENCH_OUT") or ".")
    out.mkdir(parents=True, exist_ok=True)
    # loading a scene can print or warn with its own words, a traceback carries values: none of it in the log of a job
    with (out / "compare.log").open("w", encoding="utf-8") as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                public, failed = judged(Path(sys.argv[1]), out, sys.argv[2:])
            except BaseException as error:  # noqa: BLE001
                traceback.print_exc()
                public, failed = "# Bench: red\n\nno table: compare ended with %s\n" % type(error).__name__, True
    (out / "public.md").write_text(public, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(public)
    sys.stdout.write(public)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

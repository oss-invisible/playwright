"""Probe: where do the milliseconds go in a frame of another site (F290) and in the load of a long page (F372, F460)?

A measurement, not a test, never merged. The pages and the servers are those of the tests of the package (``tests/`` at the
commit the job checks out). All arms of a machine run at once, each with a browser of its own, and take turns, so the
differences are paired.

The arms of this probe (probe/e1), all in the same run and on the same machines: ours-b (today), ours-gp (no agent of
ours in a page process until the client asks, the parent says commit, load, ready and navigations), ours-gpq (ours-gp
without the listener of the parent), ours-bare (no page actors) and retail; the three first ones have their client
attached to every window, which asks nothing of the measured page. long-cold is long-same with no process prepared and a
site never seen at every visit. init-new and cmd-new drive the pages with the client, with ours-b and ours-gp.

The second round of probe/e1 asks where the time between ours-gpq and ours-gp goes, on the four scenes with frames of
frame-* and raf-four: ours-bare, ours-gpq, ours-gp, ours-gpn (the listener asks only for the document and the location),
ours-gpm (the copy gpn told to write no page, network or runtime event on the pipe: it does the work and builds them),
ours-gpa (gpn, one pass an event and one write a turn of the loop) and ours-gpl (gp with the modules of the page
processes loaded before a command asks). cmd-new drives ours-b, ours-gp, ours-gpt (gp with marks) and ours-gpl. A
``count`` row says what an arm with the counter did in a phase (calls of its listener, events by name, writes), a
``mark`` row when each step of the first command happened, in ms from the message that started it.

The third round, on frame-many alone: ours-gp, ours-bare and ours-bare with one piece of the page session off (bare-fl,
bare-ov, bare-nb, bare-nh), retail; every arm of ours is counted.

Arms of the frame scenarios
  ours            the package with the engine under test, unchanged, driven by its client.
  ours-<copy>     the same with a copy of probe/e2/variants.py.
  retail-user     Mozilla's release, a profile used once before, the address on the command line while it was closed,
                  nobody driving it.
  retail          Mozilla's release driven by its Marionette, as the test drives it.

Arms of long-new and long-same: every one is driven by Marionette with the same gesture (new window, sized as the page of
ours, SETTLE_S, Navigate), every profile is new.
  retail          Mozilla's release.
  engine          the engine under test with no package at all.
  ours-bare       the package, the copy whose page processes get no actors; no command line, but the parent still makes
                  a target and a page session for every window.
  ours-unattached the package, unchanged; its client attaches to no window.
  ours            the package as it is used: its client attaches to every window.
  ours-<copy>     the same with a copy of probe/e2/variants.py.

Scenes: frame-same (the long page with a frame of its own site in its markup), frame-cross (one of another site),
frame-many (twenty of its own site), frame-four and raf-four (four of four sites never seen), wopen (window.open).

Arms of long-new-settled: the gesture of the client against the one of retail, with and without SETTLE_S before the goto.

Phases: ``fresh`` right after the start of the browsers, ``rest`` after REST_S seconds in which every browser stood still.

Rows: ``TRIAL {json}``, numbers and names of arms only. Times in ms. The run ends red when an arm gave no reading, or
when in some turn the arms differ on "the page is in another process than the first document of its window".
``--smoke``: two loads per arm, to see that every arm works; its numbers are not a measure.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import contextlib
import json
import os
import queue
import re
import statistics
import subprocess
import sys
import tempfile
import hashlib
import shutil
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRAPPER = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
sys.path[:0] = [str(WRAPPER / "tests"), str(WRAPPER / "scripts"), str(HERE.parent / "e3"), str(HERE.parent / "e1"), str(HERE)]

import parent  # noqa: E402
import timeline  # noqa: E402
import variants  # noqa: E402
import walked  # noqa: E402

WINDOWS = sys.platform == "win32"
LEG = "win" if WINDOWS else "linux"
CASE = "1920x1080-dpr1.0"
#: arm -> the copy of the engine it runs; the arms of Mozilla's release run none
COPY = {"ours": "ours", "ours-b": "b", "ours-gp": "gp", "ours-gpq": "gpq", "ours-bare": "bare",
        "ours-gpn": "gpn", "ours-gpm": "gpn", "ours-gpa": "gpa", "ours-gpt": "gpt", "ours-gpl": "gpl",
        "ours-b-warm": "b", "ours-gp-warm": "gp", "ours-bare-warm": "bare",
        "bare-fl": "fl", "bare-ov": "ov", "bare-nb": "nb", "bare-nh": "nh", "ours-gp1": "gp1", "ours-gp12": "gp12", "ours-gp2": "gp2",
        "ours-gp3": "gp3", "ours-gp3n": "gp3n", "ours-gp4": "gp4",
        "ours-gp5": "gp5", "ours-gp5n": "gp5n", "ours-gp5np": "gp5np",
        "ours-gp5bc": "gp5bc", "ours-gp5net": "gp5net", "ours-gp5mute": "gp5mute",
        "ours-gp6": "gp6", "ours-gp6ab": "gp6ab",
        "ours-gp7": "gp7", "ours-gp7ab": "gp7ab",
        "ours-gp9": "gp9", "ours-gp9nn": "gp9nn",
        "ours-gp10": "gp10", "ours-gp10nd": "gp10nd",
        "ours-gp10c": "gp10c", "ours-gp11": "gp11", "ours-gp11n3": "gp11n3",
        "ours-gp11nb": "gp11nb", "ours-gp11nn": "gp11nn",
        "ours-gp11-tab": "gp11", "ours-gp11-once": "gp11",
        "ours-gp13": "gp13", "ours-gp13nn": "gp13nn",
        "ours-b-in": "b", "ours-b-walk": "b",
        "ours-gp14": "gp14", "ours-gp14-cp": "gp14", "ours-gp14-r": "gp14", "ours-gp14-rem": "gp14", "ours-b-r": "b",
        "ours-gp15": "gp15", "ours-gp15-cp": "gp15", "ours-gp15-rem": "gp15", "ours-gp15-cpl": "gp15",
        "ours-gp16": "gp16", "ours-gp16-cp": "gp16", "ours-gp16-cpl": "gp16",
        "ours-b-l": "b", "ours-b-cp": "b", "ours-gp17": "gp17", "ours-gp17-l": "gp17", "ours-gp17-cp": "gp17",
        "ours-gp17-cpl": "gp17", "ours-gp17-cpo": "gp17", "ours-gp17nb": "gp17nb",
        "ours-gp17nt": "gp17nt", "ours-gp17nc": "gp17nc", "ours-gp17ns": "gp17ns",
        "ours-gp17ntb": "gp17ntb", "ours-gp17ntbc": "gp17ntbc", "ours-gp22nt": "gp22nt",
        "ours-gp14nn": "gp14nn", "ours-gp17ntx": "gp17ntx", "ours-gp17ntnc": "gp17ntnc", "ours-gp17ntnr": "gp17ntnr",
        # the one run of the frames: cuts on gp22nt, one piece more at each step; only the parent speaks (form), the
        # same with the network tap never started (formnt); the same four under a client that declares events
        "ours-gp22ntd": "gp22ntd", "ours-gp22ntds": "gp22ntds", "ours-gp22ntdsw": "gp22ntdsw",
        "ours-gp22ntdswa": "gp22ntdswa", "ours-formnt": "formnt", "ours-form": "form", "ours-cp": "ours",
        "ours-form-cp": "form", "ours-gp23-cp": "gp23", "ours-form-console": "form", "ours-form-pageerror": "form",
        "ours-form-init": "form", "ours-form2": "form2", "ours-form2nt": "form2nt", "ours-form2z": "form2z",
        "ours-form2-cp": "form2",
        # the third measure (form3, form3a), and today with a script declared
        "ours-form3": "form3", "ours-form3j": "form3j", "ours-form3k": "form3k", "ours-form3-cp": "form3", "ours-form3a-cp": "form3a", "ours-form3-init": "form3",
        "ours-init": "ours"}
#: the copies whose parent process counts what it does, read by an observer notification
COUNTED = ("gpq", "gp", "gpn", "gpa", "gpt", "gpl", "bare", "fl", "ov", "nb", "nh", "gp1", "gp12", "gp2", "gp3", "gp3n", "gp4", "gp5", "gp5np", "gp5bc", "gp5net", "gp5mute", "gp5n", "gp6", "gp6ab", "gp7", "gp7ab")
#: every copy runs texts that are not published: an error of theirs may quote them, so only its type and the lines of
#: this repository it passed through leave the machine
UNPUBLISHED = tuple(COPY) + ("engine", "engine-prefs")
E1_ARMS = ("ours", "ours-b", "ours-bare", "retail")
#: a frame of the same process: B, B saying and making nothing for its frames (the floor), no actors, retail
FLOOR_ARMS = ("ours-b", "ours-bf", "ours-bare", "retail")
#: the arms whose client is attached to a page it can be asked about
CLIENT_ARMS = ("ours", "ours-b", "ours-gp", "ours-gpq", "ours-gp1", "ours-gp12", "ours-gp2", "ours-gp3", "ours-gp3n", "ours-gp4", "ours-gp5", "ours-gp5np", "ours-gp6", "ours-gp6ab", "ours-gp7", "ours-gp7ab", "ours-gp9", "ours-gp9nn", "ours-gp10", "ours-gp10nd", "ours-gp10c", "ours-gp11", "ours-gp11n3", "ours-gp11nb", "ours-gp11nn", "ours-gp11-tab", "ours-gp11-once", "ours-b-in", "ours-b-walk", "ours-gp13", "ours-gp13nn", "ours-gp14", "ours-gp14-cp", "ours-gp14-r", "ours-gp14-rem", "ours-b-r", "ours-gp15", "ours-gp15-cp", "ours-gp15-rem", "ours-gp15-cpl", "ours-gp16", "ours-gp16-cp", "ours-gp16-cpl",
                "ours-b-l", "ours-b-cp", "ours-gp17", "ours-gp17-l", "ours-gp17-cp", "ours-gp17-cpl", "ours-gp17-cpo", "ours-gp17nb",
                "ours-gp17nt", "ours-gp17nc", "ours-gp17ns", "ours-gp17ntb", "ours-gp17ntbc", "ours-gp22nt",
                "ours-gp14nn", "ours-gp17ntx", "ours-gp17ntnc", "ours-gp17ntnr",
                "ours-gp22ntd", "ours-gp22ntds", "ours-gp22ntdsw", "ours-gp22ntdswa", "ours-formnt", "ours-form", "ours-cp", "ours-form-cp", "ours-gp23-cp", "ours-form-console", "ours-form-pageerror", "ours-form-init", "ours-form2", "ours-form2nt", "ours-form2z", "ours-form2-cp",
                "ours-form3", "ours-form3j", "ours-form3k", "ours-form3-cp", "ours-form3a-cp", "ours-form3-init", "ours-init")
#: today, nothing in the page until the client asks, the same without the listener of the parent, no actors, retail
SCENE_ARMS = ("ours-b", "ours-gp", "ours-gpq", "ours-bare", "retail")
#: the arms of the second round on the scenes with frames
FRAME_ARMS = ("ours-gpq", "ours-gp", "ours-gpn", "ours-gpm", "ours-gpa", "ours-gpl", "ours-bare")
#: twenty frames born in one job: gp11, gp11 with no content of a response kept, gp11 with no network tap (two limits,
#: not forms), Mozilla's release.
#: frame-second is the same page opened while a first one, the same, has been used: a title and a click
#: gp11; its first page a tab of its own at every turn; its first page never navigated again; no network tap; the
#: release, clicked by Marionette's own input
#: here: today, gp11, gp11 with no tap and the release with the site in a process of its own; then today and the release
#: with the site in a thread of this process, as the tests have it, and today's server as it is published (walked.py)
#: now: gp13 (gp11 without piece 3 and without putting off the events of the frames, popups as today), gp13 with the
#: network tap never started, gp11nn and the release, every site in a process of its own
#: now (gp15): one listener per process for the lines, and the agents born at the first one. gp14 as it is and gp15
#: with no listener; gp15 with console and pageerror; with what a remote client declares for every page (server side);
#: with console and pageerror and every frame writing a line. And the release.
#: now (gp16): the listener of a process is always on, and a page that wrote holds its load states. gp14 as it is
#: and gp16 with no listener; gp16 with console and pageerror; the same and every frame writing. And the release.
#: now (gp17): gp17 with no listener and frames that say nothing; every frame writing a line nobody listens to; a
#: line heard (console and pageerror declared); the same with an object in the line; gp17nb. And the release.
#: now: where the milliseconds of twenty mute frames are. gp13nn (the good reference), gp17, and gp17 with one piece
#: out: the tap not started (nt), no listener of WebNavigation (nc), no pagehide/dialog listener (ns). And the release.
#: now: the steps from gp13nn to gp17nt, cumulative in the code, and gp17nt that listens and reads nothing
MANY_ARMS = ("ours-gp13nn", "ours-gp14nn", "ours-gp17ntx", "ours-gp17ntnc", "ours-gp17ntnr", "ours-gp17nt",
             "ours-gp22nt", "retail")
#: the third measure. Twenty frames, nothing declared: Mozilla's release, today, form2, form3
LADDER_ARMS = ("retail", "ours", "ours-form3", "ours-form3j", "ours-form3k")
#: twenty frames, a client that listens to console and pageerror: release, form3, form3 with the agents' lines, gp23
HEARD_ARMS = ("retail", "ours-form3-cp", "ours-form3a-cp", "ours-gp23-cp")
#: no frame, one frame of another site, a popup
FORM_ARMS = ("retail", "ours", "ours-formnt", "ours-form")
#: a thousand lines of a loaded page
SAID_ARMS = ("retail", "ours-form2", "ours-form2-cp")
#: a page in a process of its own: none prepared (long-cold), three pages one after the other as shipped (long-row)
NEW_ARMS = ("retail", "ours", "ours-form3", "ours-init", "ours-form3-init")
ROW_READINGS = ("load1", "load2", "load3")
#: a page with no frame on a site never seen, with no declaration, saying nothing and saying one line
ONE_ARMS = ("ours-b", "ours-b-l", "ours-gp17", "ours-gp17-l", "retail", "retail-l")
#: a thousand lines written by a loaded page, with no listener and with one
LINES_ARMS = ("ours-b", "ours-b-cp", "ours-gp17", "ours-gp17-cp", "retail")
#: end of the name of an arm -> what the site of its pages writes
WRITES = (("-l", "+line"), ("-cpl", "+line"), ("-cpo", "+object"))
LINES_READINGS = ("lines",)
LINES_PAGE = """<!doctype html><meta charset=utf-8><body><p>lines</p><script>
addEventListener("load", () => setTimeout(() => {
  const start = performance.now();
  for (let i = 0; i < 1000; i++) console.log("x");
  window.lines = {lines: performance.now() - start};
}, 100));
</script>"""
#: the events a client of the arm declares on its context
DECLARES = {"ours-gp15-cp": ("console", "weberror"), "ours-gp15-cpl": ("console", "weberror"),
            "ours-gp16-cp": ("console", "weberror"), "ours-gp16-cpl": ("console", "weberror"),
            "ours-b-cp": ("console", "weberror"), "ours-gp17-cp": ("console", "weberror"),
            "ours-gp17-cpl": ("console", "weberror"), "ours-gp17-cpo": ("console", "weberror"),
            "ours-cp": ("console", "weberror"), "ours-form-cp": ("console", "weberror"),
            "ours-gp23-cp": ("console", "weberror"), "ours-form-console": ("console",),
            "ours-form-pageerror": ("weberror",), "ours-form2-cp": ("console", "weberror"),
            "ours-form3-cp": ("console", "weberror"), "ours-form3a-cp": ("console", "weberror")}
#: what a remote client has every page of its server observe (``remote._SharedServer.pages_always_hear``)
REMOTE = frozenset({"networkIdle", "pageError", "webSocket"})
#: what the server has its context listening to, for the arms of MANY_ARMS
LISTENED = {"ours-gp14": set(), "ours-gp15": set(), "ours-gp15-cp": {"console", "pageError"},
            "ours-gp15-cpl": {"console", "pageError"}, "ours-gp15-rem": set(REMOTE),
            "ours-gp16": set(), "ours-gp16-cp": {"console", "pageError"}, "ours-gp16-cpl": {"console", "pageError"},
            "ours-b": set(), "ours-b-l": set(), "ours-b-cp": {"console", "pageError"}, "ours-gp17": set(),
            "ours-gp17-l": set(), "ours-gp17-cp": {"console", "pageError"}, "ours-gp17-cpl": {"console", "pageError"},
            "ours-gp17-cpo": {"console", "pageError"}, "ours-gp17nb": set(),
            "ours-gp13nn": set(), "ours-gp17nt": set(), "ours-gp17nc": set(), "ours-gp17ns": set(),
            "ours-gp17ntb": set(), "ours-gp17ntbc": set(), "ours-gp22nt": set(),
            "ours-gp14nn": set(), "ours-gp17ntx": set(), "ours-gp17ntnc": set(), "ours-gp17ntnr": set(),
            "ours": set(), "ours-gp22ntd": set(), "ours-gp22ntds": set(), "ours-gp22ntdsw": set(),
            "ours-gp22ntdswa": set(), "ours-formnt": set(), "ours-form": set(), "ours-cp": {"console", "pageError"},
            "ours-form-cp": {"console", "pageError"}, "ours-gp23-cp": {"console", "pageError"},
            "ours-form-console": {"console"}, "ours-form-pageerror": {"pageError"}, "ours-form-init": set(),
            "ours-form2": set(), "ours-form2nt": set(), "ours-form2z": set(), "ours-form2-cp": {"console", "pageError"},
            "ours-form3": set(), "ours-form3j": set(), "ours-form3k": set(), "ours-form3-init": set(), "ours-init": set(), "ours-form3-cp": {"console", "pageError"},
            "ours-form3a-cp": {"console", "pageError"}}
#: the arms whose site lives in the process of the client
IN_THE_PROCESS = ("ours-b-in", "ours-b-walk", "retail-in")
#: an arm that only says what a part is worth: without a number it does not make the run red
LIMIT_ARMS = ()
#: with --profile, on frame-many: the arms recorded, and ours-gp5n, gp5 with a call counter in every function of the
#: parent's driver, which is not recorded
PROFILE_ARMS = ("ours-gp5", "ours-gp5n", "ours-bare", "retail")
#: hands out the counts of ours-gp5n since the last call, and zeroes them
FN_JS = """const s = Cc['@mozilla.org/supports-string;1'].createInstance(Ci.nsISupportsString);
Services.obs.notifyObservers(s, 'e2-fn'); return s.data;"""
#: the arms a client is attached to when their browser starts, in the scenes of long_page
ATTACHED = CLIENT_ARMS + ("ours-gpn", "ours-gpm", "ours-gpa", "ours-gpl", "ours-gp5bc", "ours-gp5net", "ours-gp5mute", "ours-gp5n")
#: scenes in which the client gives commands to the page it measures: the arms it can drive
DRIVEN_ARMS = ("ours-b", "ours-gp")
#: the first command: today, parent-only, parent-only with marks, parent-only with the modules loaded before
COMMAND_ARMS = ("ours-b", "ours-b-warm", "ours-gp", "ours-gp-warm", "ours-bare", "ours-bare-warm")
#: the start of a browser: a new profile against a new profile with the script cache of a session before; Mozilla's
#: release with a new profile and with the whole profile of a session before
START_ARMS = ("ours-bare", "ours-bare-warm", "ours-gp", "ours-gp-warm", "retail", "retail-used")
START_READINGS = ("launch", "first_page", "first_ask")
#: B, B making the actor of a window.open() in the loop of the call, no actors, retail
WOPEN_ARMS = ("ours-b", "ours-bo", "ours-bare", "retail")
F290_ARMS = ("ours-b", "ours-bc", "ours-bare", "retail")
#: f290p-*, framep-*: the page of f290-*, frame-*, with the time of the pieces of one arm
PIECE_ARMS = ("ours-b", "ours-pf", "ours-bare")
ARMS_OF = {"lines": SAID_ARMS, "wopen": FORM_ARMS, "long-same": FORM_ARMS, "long-cold": NEW_ARMS, "long-row": NEW_ARMS,
           "frame-heard": HEARD_ARMS, "hot-same": E1_ARMS, "frame-same": SCENE_ARMS, "frame-script": FLOOR_ARMS, "frame-cross": FORM_ARMS, "frame-many": LADDER_ARMS, "frame-second": MANY_ARMS, "frame-four": FRAME_ARMS, "raf-four": FRAME_ARMS, "init-new": DRIVEN_ARMS, "cmd-new": COMMAND_ARMS, "start": START_ARMS, "append": FLOOR_ARMS, "nodes-new": E1_ARMS, "ask": CLIENT_ARMS,
           "f290-new": F290_ARMS, "f290-warm": F290_ARMS,
           "f290p-new": PIECE_ARMS, "f290p-warm": PIECE_ARMS, "framep-same": PIECE_ARMS, "framep-script": PIECE_ARMS}
#: the head of the page of hot-same and hot-profile: a hundred scripts whose functions stay alive and were run enough
#: to be compiled
HOT = "".join(
    "<script>(function(){function a(n){return n+%d}function b(n){return a(n)*2}function c(n){return b(n)-1}"
    "function d(n){return c(n)+b(n)}var s=0;for(var i=0;i<2000;i++)s+=d(i);(self.kept=self.kept||[]).push(d);"
    "self.hotSum=(self.hotSum||0)+s})()</script>" % i for i in range(100))
#: Turns of each phase: (fresh, rest).
TURNS = {"lines": (10, 30), "wopen": (16, 60), "long-cold": (10, 30), "long-row": (8, 24), "frame-heard": (10, 18), "f290-new": (24, 64), "f290-warm": (64, 256), "f290p-new": (24, 64), "f290p-warm": (64, 256), "long-new": (8, 24), "long-same": (10, 30), "long-new-settled": (8, 24), "long-profile": (2, 6), "hot-same": (10, 30), "hot-profile": (2, 6), "frame-same": (10, 30), "framep-same": (10, 30), "framep-script": (10, 30), "nodes-new": (8, 24), "frame-script": (10, 30), "frame-cross": (10, 30), "frame-many": (10, 18), "frame-second": (4, 18), "frame-four": (10, 30), "raf-four": (8, 20), "init-new": (6, 14), "cmd-new": (12, 36), "start": (8, 32), "append": (10, 30), "ask": (5, 20)}
REST_S = 30
SMOKE = False
LONG_READINGS = ("dom_content_loaded", "load", "longest_gap", "after_dcl")  # after_dcl: load minus DOMContentLoaded
NODES_READINGS = ("dom_content_loaded", "load", "after_dcl", "nodes_made", "nodes_layout")
#: ms the client waits for each call: the two gotos, then the first and the second thing asked after each
ASK_READINGS = ("goto", "eval1", "eval2", "goto_eval1", "goto_after_eval", "click1", "click2", "goto_click1")
NODES_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return {times: {dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd,
                  nodes_made: Number(document.body.dataset.made), nodes_layout: Number(document.body.dataset.layout)}}; })()"""
NODES_READY_JS = "(() => !!(document.body && document.body.dataset.layout) && performance.getEntriesByType('navigation')[0].loadEventEnd > 0)()"
#: the minor collections of ours-ba, counted in its parent process, in a preference of that run
HEAR_SWEEPS_JS = """Services.ppmm.addMessageListener('e1:gc', () => Services.prefs.setIntPref('e1.swept', Services.prefs.getIntPref('e1.swept', 0) + 1));"""
SWEEPS_JS = """return Services.prefs.getIntPref('e1.swept', 0);"""
#: the pieces: every process says [label, ms] pairs, kept until an observer notification takes them and starts again
HEAR_PIECES_JS = """const kept = {};
Services.ppmm.addMessageListener('e1:t', {receiveMessage: m => { for (const [l, ms] of m.data) (kept[l] ||= []).push(ms); }});
Services.obs.addObserver({observe: s => { s.QueryInterface(Ci.nsISupportsString).data = JSON.stringify(kept);
  for (const l of Object.keys(kept)) delete kept[l]; }}, 'e1-read');"""
PIECES_JS = """const s = Cc['@mozilla.org/supports-string;1'].createInstance(Ci.nsISupportsString);
Services.obs.notifyObservers(s, 'e1-read'); return s.data;"""
#: what the parent of a counted copy did since the last read
COUNTS_JS = """const s = Cc['@mozilla.org/supports-string;1'].createInstance(Ci.nsISupportsString);
Services.obs.notifyObservers(s, 'e2-counts'); return s.data;"""
#: from here on the parent of this browser builds its page, network and runtime events and writes none
MUTE_JS = """Services.obs.notifyObservers(null, 'e2-mute');"""
#: The process of the document the selected tab of the newest window shows.
PID_JS = """const w = Array.from(Services.wm.getEnumerator("navigator:browser")).pop();
return JSON.stringify(w.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.osPid);"""


def row(**values):
    values["leg"] = LEG
    print("TRIAL " + json.dumps(values, separators=(",", ":")), flush=True)


BEGAN = time.perf_counter()


def step(name, **more):
    """Where the script is: with it a run that is stopped says how far it went."""
    row(kind="step", step=name, at=round(time.perf_counter() - BEGAN, 1), **more)


#: long-profile: {"folder": where the profiles are written, "windows": {arm: [...]}}
PROFILE = None


#: the times of the navigation, in ms from its start
TIMING_JS = """(() => { const n = performance.getEntriesByType('navigation')[0];
  return Object.fromEntries(['fetchStart', 'requestStart', 'responseStart', 'responseEnd', 'domInteractive',
    'domContentLoadedEventStart', 'domContentLoadedEventEnd', 'loadEventEnd'].map(k => [k, n[k]])); })()"""
#: written by the browser while it runs: the file that MOZ_PROFILER_SHUTDOWN writes at the quit does not parse
DUMP_JS = """const done = arguments[arguments.length - 1];
Services.profiler.dumpProfileToFileAsync(arguments[0]).then(() => done("written"), error => done(String(error.name)));"""


def profiled():
    """The variables that make the browser launched now record itself."""
    return {"MOZ_PROFILER_STARTUP": "1", "MOZ_PROFILER_STARTUP_INTERVAL": "0.25", "MOZ_PROFILER_STARTUP_FEATURES": "js,cpu,ipcmessages",
            "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain", "MOZ_PROFILER_STARTUP_ENTRIES": "33554432"}


def dump_profiles(scenario, machine, drivers, failed):
    """Each recorded browser writes what it has in its buffers, asked from its own chrome."""
    for arm, driver in drivers.items():
        if arm == "ours-gp5n":
            continue
        try:
            session = driver.session
            session.call("chrome", "WebDriver:SetTimeouts", {"script": 240000})
            path = os.path.join(PROFILE["folder"], arm + ".json")
            said = session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": DUMP_JS, "args": [path]})["value"]
            row(kind="note", scenario=scenario, machine=machine, arm=arm, dump=said)
        except Exception as error:  # noqa: BLE001
            failed.add(arm, error)


def profile_report(scenario, machine, arms, failed):
    names = timeline.Names()
    for which, counted in PROFILE.get("calls", {}).items():
        calls = collections.Counter()
        for one in counted:
            calls.update(one)
        for item in parent.chunks("fncount", {"which": which, "of": len(counted)},
                                  [[key, round(n / len(counted), 2)] for key, n in calls.most_common(200)]):
            row(scenario=scenario, machine=machine, arm="ours-gp5n", **item)
    for arm in sorted(arms, key=lambda arm: arm not in timeline.ARMS_WITH_PUBLIC_NAMES):  # the release first
        if arm == "ours-gp5n":
            continue
        path = os.path.join(PROFILE["folder"], arm + ".json")
        try:
            row(kind="note", scenario=scenario, machine=machine, arm=arm, profile_bytes=os.path.getsize(path))
            profile, items = timeline.read(path)
            if profile is not None:
                if arm in timeline.ARMS_WITH_PUBLIC_NAMES:
                    names.learn(profile)
                items = list(parent.rows(profile, PROFILE["windows"][arm], names))
            for item in items:
                row(scenario=scenario, machine=machine, arm=arm, **item)
            del profile
            if not any(item.get("kind") == "pmean" for item in items):
                raise RuntimeError("no document is found in the profile")
        except Exception as error:  # noqa: BLE001
            failed.add(arm, error)
        finally:
            with contextlib.suppress(OSError):
                os.remove(path)


def told(error):
    """The first line of an error and where it was raised: no key and no address inside the browser leaves the machine."""
    first = (str(error).splitlines() or [""])[0]
    frames = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)][-5:]
    return "%s at %s: %s" % (type(error).__name__, " ".join(frames), re.sub(r"tk1\.[\w.-]+|(chrome|resource)://\S+", "[cut]", first)[:200])


def middle(values):
    ordered = sorted(values)
    cut = len(ordered) // 4
    return statistics.fmean(ordered[cut:len(ordered) - cut])


def orders(names):
    """A Williams square, as ``tests/test_the_times_of_a_long_page_e2e.py``."""
    n = len(names)
    first = [0] + [(i + 1) // 2 if i % 2 else n - i // 2 for i in range(1, n)]
    rows = [[(place + shift) % n for place in first] for shift in range(n)]
    if n % 2:
        rows += [line[::-1] for line in rows]
    return [tuple(names[i] for i in line) for line in rows]


# --- the browsers --------------------------------------------------------------------------------------------------

class Own:
    """One browser of the package in a thread of its own: the sync client allows one per thread."""

    def __init__(self):
        self.todo, self.done = queue.Queue(), queue.Queue()
        self.launch = self.browser = None
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            job = self.todo.get()
            try:
                self.done.put((True, job()))
            except BaseException as error:  # noqa: BLE001
                self.done.put((False, error))

    def call(self, job):
        self.todo.put(job)
        ok, value = self.done.get(timeout=300)
        if ok:
            return value
        raise value

    def open(self, arm, **extra):
        from _window_origin import launch_case

        copies = Path(os.environ["VARIANTS_DIR"])
        os.environ["INVISIBLE_SEAL_FILE"] = str(copies / (COPY[arm] + ".seal.json"))  # read by the launch
        self.launch = launch_case(binary_of(COPY[arm]), CASE, **extra)
        self.browser = self.call(self.launch.__enter__)

    def close(self):
        if self.browser is not None:
            try:
                self.call(lambda: self.launch.__exit__(None, None, None))
            except Exception:  # noqa: BLE001  a browser that does not close must not take the rows with it
                pass


def binary_of(copy):
    return str(Path(os.environ["VARIANTS_DIR"]) / copy / ("firefox.exe" if WINDOWS else "firefox"))


def user_release(binary, extra):
    """A ``Release`` of ``third_load`` with a profile used once before; on Windows on a desktop of its own, as ours."""
    import third_load
    from _retail_reference import HIDDEN_PREFS, PROFILE_PREFS

    prefs = dict(PROFILE_PREFS)
    prefs.pop("marionette.port")
    prefs.update(third_load.USED)
    prefs.update(HIDDEN_PREFS)
    prefs.update(extra)

    class UserRelease(third_load.Release):
        desktop = None
        log = None

        def start(self, *args, waiting=True, log=True):
            if self.desktop is None:
                return super().start(*args, waiting=waiting, log=log)
            from _hidden_desktop import popen_on

            command = [self.binary, "-profile", self.profile, *args]
            if waiting:
                command.insert(1, "-wait-for-browser")
            process = popen_on(self.desktop.name, command, dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1"), self.log)
            self.processes.append(process)
            return process

    release = UserRelease(binary, prefs)
    if WINDOWS:
        from invisible_core import make_virtual_display

        release.desktop = make_virtual_display()
        release.desktop.start()
        release.log = tempfile.TemporaryFile()
    asyncio.run(third_load.warm_up(release, prefs))
    release.write(prefs)
    return release


def window_of(release, shape):
    """The window the release opens next: at the origin, with the outer size of the window of ours."""
    window = {"screenX": "0", "screenY": "0", "width": str(int(shape[0])), "height": str(int(shape[1])), "sizemode": "normal"}
    Path(release.profile, "xulstore.json").write_text(
        json.dumps({"chrome://browser/content/browser.xhtml": {"main-window": window}}), encoding="utf-8")


#: variables of the display of a session are its own, never those of another browser
OWN_DISPLAY = ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")


def of_the_package(copy="ours"):
    """The preferences in ``user.js`` of the browser ``ours`` runs, and what its environment has more than ours: what the
    package gives the engine. Neither is ever printed."""
    import psutil

    under = os.path.normcase(os.path.realpath(Path(binary_of(copy)).parent)) + os.sep
    for process in psutil.process_iter(["exe", "cmdline"]):
        exe, line = process.info["exe"], process.info["cmdline"] or []
        if (exe and os.path.normcase(os.path.realpath(exe)).startswith(under) and "-contentproc" not in line
                and "-profile" in line[:-1]):
            text = Path(line[line.index("-profile") + 1], "user.js").read_text("utf-8")
            prefs = dict(json.loads("[%s]" % inner) for inner in re.findall(r"^user_pref\((.*)\);\r?$", text, re.M))
            variables = {name: value for name, value in process.environ().items()
                         if os.environ.get(name) != value and name not in OWN_DISPLAY}
            return prefs, variables
    raise RuntimeError("the browser of ours was not found")


@contextlib.contextmanager
def with_variables(variables):
    before = {name: os.environ.get(name) for name in variables}
    os.environ.update(variables)
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def on_the_command_line(address, shape):
    """The arguments that open ``address`` in a window of the outer size of ours; one argument each, as the client asks."""
    return ["--new-window=" + address, "--width=%d" % shape[0], "--height=%d" % shape[1], "--left=0", "--top=0"]


class Failed:
    """The arms that failed: one row each, and no more turns for them."""

    def __init__(self, scenario, machine):
        self.scenario, self.machine, self.arms = scenario, machine, set()

    def add(self, arm, error):
        self.arms.add(arm)
        if arm in UNPUBLISHED:
            lines = ["%s:%d" % (Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)]
            text = "%s at %s" % (type(error).__name__, " ".join(lines[-6:]))
        else:
            text = told(error)
        row(kind="error", scenario=self.scenario, machine=self.machine, arm=arm, error=text)


def take_turns(scenario, machine, visit, failed, pause, keep, summarise):
    """``visit(arm)`` for every arm in a Williams square, the fresh turns and then, after the rest, the others."""
    fresh, rest = (1, 1) if SMOKE else TURNS[scenario]
    square = orders(list(ARMS_OF[scenario]))
    turn = (machine - 1) % len(square)
    for phase, turns in (("fresh", fresh), ("rest", rest)):
        if phase == "rest":
            threading.Event().wait(2 if SMOKE else REST_S)
        for _ in range(turns):
            pause()
            for arm in square[turn % len(square)]:
                if arm in failed.arms:
                    continue
                if SMOKE:
                    step("visit", phase=phase, arm=arm)
                try:
                    keep(phase, arm, visit(arm))
                except Exception as error:  # noqa: BLE001  one arm that fails leaves the others
                    failed.add(arm, error)
            turn += 1
        summarise(phase)


def arm_rows(scenario, machine, phase, reading, by_arm):
    for arm, values in by_arm.items():
        if values:
            row(kind="arm", scenario=scenario, machine=machine, phase=phase, arm=arm, reading=reading, n=len(values),
                middle=round(middle(values), 3))
            row(kind="raw", scenario=scenario, machine=machine, phase=phase, arm=arm, reading=reading,
                values=[round(v, 2) for v in values])


#: CPU spent since it started (ms) and memory (MiB) of the parent process and of the content processes alive now
PROC_JS = """return ChromeUtils.requestProcInfo().then(p => JSON.stringify([
  Math.round(p.cpuTime / 1e6), Math.round(p.memory / 1048576),
  Math.round(p.children.reduce((s, c) => s + c.cpuTime, 0) / 1e6),
  Math.round(p.children.reduce((s, c) => s + c.memory, 0) / 1048576), p.children.length]));"""
PROC_COLUMNS = ("parent_cpu_ms", "parent_mib", "content_cpu_ms", "content_mib", "content_processes")


def pieces_rows(session, scenario, machine, phase, visits, failed):
    """The pieces the processes of ours-pf said since the last call, one row a label."""
    threading.Event().wait(2)   # the last pairs are said at an idle moment
    try:
        said = session.call("chrome", "WebDriver:ExecuteScript", {"script": PIECES_JS, "args": []})
        said = json.loads(said["value"] if isinstance(said, dict) else said)
    except Exception as error:  # noqa: BLE001
        failed.add("ours-pf", error)
        return
    if not said:
        RED.append("no pieces")
    for label, values in sorted(said.items()):
        ordered = sorted(values)
        row(kind="piece", scenario=scenario, machine=machine, phase=phase, label=label, n=len(ordered),
            visits=visits, per_visit=round(sum(ordered) / max(visits, 1), 4), middle=round(middle(ordered), 4),
            high=round(ordered[int(len(ordered) * 0.9)], 4))


# --- F290: a frame of another site -------------------------------------------------------------------------------

def f290(scenario, machine, failed):
    """The time a frame of another site tells, from the end of its answer to its first script. Every arm is driven by
    Marionette, the client of the package attached and asking nothing."""
    import _marionette
    import test_a_frame_of_another_site_starts_as_on_retail_e2e as case
    from _retail_reference import RetailSession, retail_executable
    from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS
    from _waits import wait_until
    from _window_origin import CASES

    keep_site = scenario.endswith("-warm")
    arms = ARMS_OF[scenario]
    sites = {arm: case._Site() for arm in arms}
    for site in sites.values():
        threading.Thread(target=site.serve_forever, daemon=True).start()
    times = {phase: {arm: [] for arm in arms} for phase in ("fresh", "rest")}
    own, references, sessions = {}, [], {}
    counter = [0]

    def address():
        counter[0] += 1
        return "127.0.0.2" if keep_site else "127.0.%d.%d" % (1 + counter[0] // 250, 1 + counter[0] % 250)

    def launch(arm, extra_args=()):
        folder = Path(os.environ["VARIANTS_DIR"]) / COPY[arm]
        before = profiles_of(folder)
        extra = _marionette.launch(PRODUCT_FOCUS_PREFS)
        extra["extra_args"] += list(extra_args)
        if not extra_args:
            extra["profile_dir"] = tempfile.mkdtemp(prefix="e2-profile-")
        own[arm] = Own()
        own[arm].open(arm, **extra)
        if not extra_args:
            return extra["profile_dir"]
        wait_until(lambda: profiles_of(folder) - before, 60, lambda: threading.Event().wait(0.2))
        new = profiles_of(folder) - before
        assert len(new) == 1, "%d new profiles" % len(new)
        return new.pop()

    try:
        shape = None
        for arm in arms:
            try:
                if arm in CLIENT_ARMS:
                    profile = launch(arm)
                    page = own[arm].call(own[arm].browser.new_page)
                    sessions[arm] = attached(profile).session
                    if arm == "ours-pf":
                        sessions[arm].call("chrome", "WebDriver:ExecuteScript", {"script": HEAR_PIECES_JS, "args": []})
                    shape = shape or own[arm].call(lambda: page.evaluate("[outerWidth, outerHeight]"))
                elif arm == "ours-bare":
                    sessions[arm] = attached(launch(arm, on_the_command_line("about:blank", shape))).session
                else:
                    reference = RetailSession(retail_executable(), CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS),
                                              hidden=True)
                    reference.warm = True
                    reference.__enter__()
                    references.append(reference)
                    reference.set_window_size(tuple(shape))
                    sessions[arm] = reference
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        row(kind="note", scenario=scenario, machine=machine, outer=shape)
        served = dict.fromkeys(arms, 0)

        def visit(arm):
            served[arm] += 1
            session = sessions[arm]
            goto = lambda url: session.call("content", "WebDriver:Navigate", {"url": url})
            return sites[arm].visit(goto, "%s-%d" % (arm, served[arm]), address(), keep_site)

        def keep(phase, arm, got):
            times[phase][arm].append(got)

        def pause():
            if not keep_site:
                threading.Event().wait(case.PAUSE_MS / 1000)

        counted = [0]

        def summarise(phase):
            arm_rows(scenario, machine, phase, "ms", times[phase])
            if "ours-pf" not in sessions or "ours-pf" in failed.arms:
                return
            visits, counted[0] = served["ours-pf"] - counted[0], served["ours-pf"]
            pieces_rows(sessions["ours-pf"], scenario, machine, phase, visits, failed)

        take_turns(scenario, machine, visit, failed, pause, keep, summarise)
    finally:
        for arm, session in sessions.items():
            if arm != "retail":
                try:
                    session._marionette.close()
                except Exception:  # noqa: BLE001
                    pass
        for reference in references:
            try:
                reference.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                row(kind="error", scenario=scenario, machine=machine, arm="close", error=type(error).__name__)
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.shutdown()
            site.server_close()
    return [arm for arm in arms if not times["rest"][arm]]


# --- F372 and F460: a long page in another language ---------------------------------------------------------------

def profiles_of(folder):
    """The ``-profile`` folders of the running engine processes whose executable is under ``folder``."""
    import psutil

    under = os.path.normcase(os.path.realpath(folder)) + os.sep
    found = set()
    for process in psutil.process_iter(["exe", "cmdline"]):
        exe, command = process.info["exe"], process.info["cmdline"]
        if exe and command and "-profile" in command[:-1] and os.path.normcase(os.path.realpath(exe)).startswith(under):
            found.add(command[command.index("-profile") + 1])
    return found


def attached(profile):
    """A Marionette session on a browser that is already running, and the driver the test has for retail."""
    import webfont_probe
    from _retail_reference import RetailDriver, RetailSession

    session = RetailSession.__new__(RetailSession)
    session._marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port(Path(profile), timeout=120))
    session._context = None
    session._marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
    return RetailDriver(session)


def pid_of(session):
    return json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": PID_JS, "args": []})["value"])


def unlike(changes):
    """The turns in which the arms do not agree on "the process changed after the answer": ``changes`` is
    {turn: {arm: True or False}}."""
    return sorted(turn for turn, by_arm in changes.items() if len(set(by_arm.values())) > 1)


def process_rows(scenario, machine, changes):
    """One row per arm and one for the check. True when some turn differs."""
    arms = sorted({arm for by_arm in changes.values() for arm in by_arm})
    for arm in arms:
        seen = [by_arm[arm] for by_arm in changes.values() if arm in by_arm]
        row(kind="process", scenario=scenario, machine=machine, arm=arm, changed=sum(seen), n=len(seen))
    differ = unlike(changes)
    row(kind="check", scenario=scenario, machine=machine, turns=len(changes), differ=len(differ),
        first=[["%s-%d" % turn, changes[turn]] for turn in differ[:3]])
    return bool(differ)


def served(case, pages, headers=()):
    """A site of the test that answers ``pages`` (path -> document) and leaves every other path to its own handler."""
    site = case._Site()
    base = site._handler

    class Handler(base):
        def do_GET(self):
            if self.path not in pages:
                return base.do_GET(self)
            body = pages[self.path].replace(b"{port}", str(self.server.server_port).encode())
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in headers:
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

    site._handler = Handler
    return site


#: the frames a script appends to a loaded page, one a task: the first and then 200 more, each removed after it was
#: timed. `append_*` is the time inside appendChild, `task_*` the time from before it to the next task, which holds
#: what the call left to a task.
APPEND_PAGE = """<!doctype html><meta charset=utf-8><body><p>append</p><script>
addEventListener("load", () => setTimeout(async () => {
  const channel = new MessageChannel();
  let wake = null;
  channel.port1.onmessage = () => wake();
  const next = () => new Promise(resolve => { wake = resolve; channel.port2.postMessage(0); });
  const inside = [], task = [];
  for (let i = 0; i <= 200; i++) {
    const frame = document.createElement("iframe");
    const before = performance.now();
    document.body.appendChild(frame);
    const appended = performance.now();
    await next();
    task.push(performance.now() - before);
    inside.push(appended - before);
    frame.remove();
    await next();
  }
  const mean = values => values.reduce((a, b) => a + b, 0) / values.length;
  const p95 = values => values.slice().sort((a, b) => a - b)[Math.ceil(values.length * 0.95) - 1];
  window.appended = {append_first: inside[0], append_mean: mean(inside.slice(1)), append_p95: p95(inside.slice(1)),
    task_first: task[0], task_mean: mean(task.slice(1)), task_p95: p95(task.slice(1))};
}, 300));
</script>"""
APPEND_READINGS = ("append_first", "append_mean", "append_p95", "task_first", "task_mean", "task_p95")


#: a loaded page opens a tab of its own site, writes in it before it has loaded, and waits for its load: every time is
#: from before window.open, on the clocks of the two pages
OPENER_PAGE = """<!doctype html><meta charset=utf-8><body><p>opener</p><script>
addEventListener("load", () => setTimeout(() => {
  const t0 = performance.now();
  const opened = window.open("/popup", "_blank");
  const t1 = performance.now();
  opened.document.title = "x";
  opened.document.body.appendChild(opened.document.createElement("p"));
  const t2 = performance.now();
  addEventListener("message", event => {
    const t3 = performance.now();
    const origin = event.data.origin - (performance.timeOrigin + t0);
    window.opened = {open_call: t1 - t0, open_after: t2 - t1, popup_origin: origin,
      popup_response: origin + event.data.response, popup_dcl: origin + event.data.dcl,
      popup_load: origin + event.data.load, popup_posted: t3 - t0};
    opened.close();
  }, {once: true});
}, 300));
</script>"""
POPUP_PAGE = """<!doctype html><meta charset=utf-8><body><p>popup</p><script>
addEventListener("load", () => setTimeout(() => {
  const entry = performance.getEntriesByType("navigation")[0];
  opener.postMessage({origin: performance.timeOrigin, response: entry.responseEnd,
                      dcl: entry.domContentLoadedEventEnd, load: entry.loadEventEnd}, "*");
}, 0));
</script>"""
WOPEN_READINGS = ("open_call", "open_after", "popup_origin", "popup_response", "popup_dcl", "popup_load", "popup_posted")
#: the preferences of a scene, the same for every arm: a page that opens without a gesture, and clocks not rounded
SCENE_PREFS = {"lines": {"privacy.reduceTimerPrecision": False},
               "wopen": {"dom.disable_open_during_load": False, "privacy.reduceTimerPrecision": False},
               "long-cold": {"dom.ipc.processPrelaunch.enabled": False}}
#: [documents of the tree of the selected tab of the newest window that have the actor of the driver, documents of it]
ACTORS_JS = """const w = Array.from(Services.wm.getEnumerator("navigator:browser")).pop();
const tree = [w.gBrowser.selectedBrowser.browsingContext];
let made = 0, total = 0;
while (tree.length) {
  const context = tree.pop();
  tree.push(...context.children);
  total++;
  try { if (context.currentWindowGlobal.getExistingActor("JugglerFrame")) made++; } catch (e) {}
}
return JSON.stringify([made, total]);"""


#: [last number of an actor of the driver made in the process of the page of the selected tab, that process, the type of
#: an error]: the actor of a new frame is asked for and its number read (the counter of the module is of the process)
BORN_JS = """const w = Array.from(Services.wm.getEnumerator("navigator:browser")).pop();
const mm = w.gBrowser.selectedBrowser.messageManager;
const name = "e2-born-" + Date.now() + "-" + Math.random();
return new Promise(resolve => {
  const heard = message => { mm.removeMessageListener(name, heard); resolve(JSON.stringify(message.data)); };
  mm.addMessageListener(name, heard);
  mm.loadFrameScript("data:application/javascript," + encodeURIComponent(`
    let n = -1, said = "";
    try {
      const f = content.document.createElement("iframe");
      content.document.documentElement.appendChild(f);
      n = Number(f.contentWindow.windowGlobalChild.getActor("JugglerFrame").actorName.split("/").pop());
      f.remove();
    } catch (e) { said = e.name; }
    sendAsyncMessage("${name}", [n, Services.appinfo.processID, said]);
  `), false);
});"""


#: the scenes whose four frames are of four sites never seen before in the browser, one set of addresses a visit
FOUR = ("frame-four", "raf-four")
FOUR_FRAMES = "".join('<iframe src="http://127.0.{k}.%d:{port}/frame" onload="loads.push(performance.now())"></iframe>' % n
                      for n in range(2, 6))
#: the largest step between two animation frames in the 2 s after load: of their time stamps, and of the clock read in
#: the callbacks; the first callback after load; the load of the last frame
RAF_PAGE = """<!doctype html><meta charset=utf-8><body><p>four</p><script>
const loads = [];
addEventListener("load", () => {
  const start = performance.now();
  let stamp = null, at = start, gap = 0, gapNow = 0, first = 0;
  const tick = now => {
    const when = performance.now();
    if (stamp === null) first = when - start;
    else { gap = Math.max(gap, now - stamp); gapNow = Math.max(gapNow, when - at); }
    stamp = now; at = when;
    if (when - start < 2000) return requestAnimationFrame(tick);
    const n = performance.getEntriesByType("navigation")[0];
    window.raf = {dom_content_loaded: n.domContentLoadedEventEnd - n.responseEnd, load: n.loadEventEnd - n.responseEnd,
      frames_load: Math.max(...loads) - n.responseEnd, raf_first: first, raf_gap: gap, raf_gap_now: gapNow};
  };
  requestAnimationFrame(tick);
});
</script>"""
RAF_READINGS = ("dom_content_loaded", "load", "after_dcl", "frames_load", "raf_first", "raf_gap", "raf_gap_now")


def four_site(case, page):
    """``/page?k=N`` puts the four frames on 127.0.N.2 to .5."""
    site = case._Site()
    base = site._handler

    class Handler(base):
        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/page":
                body = page.replace("{k}", query.rpartition("=")[2] or "200").replace("{port}", str(self.server.server_port))
            elif path == "/frame":
                body = "<!doctype html><meta charset=utf-8><p>frame</p>"
            else:
                return base.do_GET(self)
            body = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    site._handler = Handler
    return on_every_address(case, site)


#: the first document of a page in a new context: what an init script declared, and the times of the document
INIT_PAGE = """<!doctype html><meta charset=utf-8><body><p>first</p><script>
document.documentElement.dataset.ran = String(window.declared);
addEventListener("load", () => setTimeout(() => {
  const n = performance.getEntriesByType("navigation")[0];
  document.documentElement.dataset.dcl = n.domContentLoadedEventEnd - n.responseEnd;
  document.documentElement.dataset.load = n.loadEventEnd - n.responseEnd;
}, 0));
</script>"""
#: `hot`: right after another new context took the process that was ready; `waited`: after PREALLOC_S of rest. No
#: init script is declared: the copy under test runs none before something asks
INIT_CASES = tuple("%s_%s" % (pace, script) for pace in ("hot", "waited") for script in ("plain",))
INIT_READINGS = tuple("%s_%s" % (what, one) for one in INIT_CASES for what in ("open", "goto", "sum", "dcl"))
PREALLOC_S = 1.5


def first_document(scenario, machine, failed):
    """The time to a new page of a new context and to its first document, with and without an init script declared."""
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case

    arms = ARMS_OF[scenario]
    site = served(case, {"/page": INIT_PAGE.encode("utf-8")})
    site.__enter__()
    own = {}
    times = {phase: {reading: {arm: [] for arm in arms} for reading in INIT_READINGS} for phase in ("fresh", "rest")}

    def visit(arm):
        def steps():                        # in the thread of the client of this arm
            browser, url, got = own[arm].browser, site.url("/page"), {}
            for one in INIT_CASES:
                pace, script = one.split("_")
                before = None
                if pace == "hot":
                    before = browser.new_context()
                    before.new_page().goto(url)
                context = browser.new_context()
                if script == "declared":
                    context.add_init_script("window.declared = 1;")
                if pace == "waited":
                    threading.Event().wait(PREALLOC_S)
                asked = time.perf_counter()
                page = context.new_page()
                opened = time.perf_counter()
                page.goto(url)
                gone = time.perf_counter()
                page.wait_for_function("document.documentElement.dataset.load !== undefined")
                read = page.evaluate("Object.assign({}, document.documentElement.dataset)")
                assert read["ran"] == ("1" if script == "declared" else "undefined"), "the init script: " + read["ran"]
                got["open_" + one] = (opened - asked) * 1000
                got["goto_" + one] = (gone - opened) * 1000
                got["sum_" + one] = (gone - asked) * 1000
                got["dcl_" + one] = float(read["dcl"])
                context.close()
                if before is not None:
                    before.close()
            return got

        return own[arm].call(steps)

    def keep(phase, arm, got):
        for reading in INIT_READINGS:
            times[phase][reading][arm].append(got[reading])

    def summarise(phase):
        for reading in INIT_READINGS:
            arm_rows(scenario, machine, phase, reading, times[phase][reading])

    try:
        for arm in arms:
            try:
                own[arm] = Own()
                own[arm].open(arm)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        take_turns(scenario, machine, visit, failed, lambda: None, keep, summarise)
    finally:
        for browser in own.values():
            browser.close()
        site.__exit__(None, None, None)
    return [arm for arm in arms if not times["rest"][INIT_READINGS[0]][arm]]


#: a page that draws at every animation frame and keeps the clock of each: what the first command of a client costs it
ANIMATED_PAGE = """<!doctype html><meta charset=utf-8><body><div id=box style="width:20px;height:20px;background:#000"></div><script>
window.stamps = [];
(function turn() {
  window.stamps.push(performance.now());
  document.getElementById("box").style.marginLeft = (window.stamps.length % 100) + "px";
  requestAnimationFrame(turn);
})();
</script>"""
#: `ask` and `ask2`: the first and the second command, as the client waits for them; `gap`: the largest step between two
#: frames within 60 ms of the first command; `quiet`: the largest step in the second before it
CMD_READINGS = tuple("%s_%s" % (what, pace) for pace in ("hot", "waited") for what in ("ask", "ask2", "gap", "quiet"))
SETTLE_S = 1.5


def largest_step(stamps, start, end):
    return max((b - a for a, b in zip(stamps, stamps[1:]) if b >= start and a <= end), default=0.0)


def marked_commands(events):
    """``events`` are [name, ms] of both processes. One group for each actor a command made: the marks from the message
    that started it to the answer of the command that reads the clock, in ms from that message."""
    events = sorted(events, key=lambda event: event[1])
    names = [name for name, _ in events]
    groups = []
    for at, name in enumerate(names):
        if name != "A0":
            continue
        start = max((i for i in range(at) if names[i].startswith("P.recv ")), default=None)
        end = next((i for i in range(at, len(names)) if names[i].startswith("P.sent Runtime.") and names[i].endswith(" now")
                    and not names[i].startswith("P.sent Runtime.ensureExecutionContext")), None)
        if start is None or end is None:
            continue
        seen, group = {}, {}
        for name_, when in events[start:end + 1]:
            seen[name_] = seen.get(name_, 0) + 1
            group[name_ if seen[name_] == 1 else "%s #%d" % (name_, seen[name_])] = when - events[start][1]
        groups.append(group)
    return groups


def first_command(scenario, machine, failed):
    """The first command a client gives to the page of a new context, a page that animates and has no init script."""
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case

    arms = ARMS_OF[scenario]
    site = served(case, {"/page": ANIMATED_PAGE.encode("utf-8")})
    site.__enter__()
    own = {}
    times = {phase: {reading: {arm: [] for arm in arms} for reading in CMD_READINGS} for phase in ("fresh", "rest")}
    marks_file = Path(tempfile.mkdtemp(prefix="e2-marks-")) / "marks.jsonl"
    marks = {phase: {"hot": [], "waited": []} for phase in ("fresh", "rest")}
    read_up_to, unread = [0], []

    def new_marks():
        threading.Event().wait(0.5)         # the copy writes them on an idle turn after its answer
        lines = marks_file.read_text("utf-8").splitlines() if marks_file.exists() else []
        fresh, read_up_to[0] = lines[read_up_to[0]:], len(lines)
        return marked_commands([event for line in fresh for event in json.loads(line)])

    def visit(arm):
        def steps():                        # in the thread of the client of this arm
            browser, url, got = own[arm].browser, site.url("/page"), {}
            for pace in ("hot", "waited"):
                before = None
                if pace == "hot":
                    before = browser.new_context()
                    before.new_page().goto(url)
                context = browser.new_context()
                if pace == "waited":
                    threading.Event().wait(PREALLOC_S)
                page = context.new_page()
                page.goto(url)
                threading.Event().wait(SETTLE_S)
                asked = time.perf_counter()
                at = page.evaluate("performance.now()")
                answered = time.perf_counter()
                threading.Event().wait(0.5)
                again = time.perf_counter()
                page.evaluate("performance.now()")
                got["ask2_" + pace] = (time.perf_counter() - again) * 1000
                got["ask_" + pace] = (answered - asked) * 1000
                stamps = page.evaluate("window.stamps")
                assert len(stamps) > 30, "frames: %d" % len(stamps)
                got["gap_" + pace] = largest_step(stamps, at - 60, at + 60)
                got["quiet_" + pace] = largest_step(stamps, at - 1000, at - 100)
                context.close()
                if before is not None:
                    before.close()
            return got

        got = own[arm].call(steps)
        if arm == "ours-gpt":
            unread.append(new_marks())
        return got

    def keep(phase, arm, got):
        for reading in CMD_READINGS:
            times[phase][reading][arm].append(got[reading])
        if arm == "ours-gpt":
            found = unread.pop()
            if len(found) >= 2:             # the last two commands that made an actor: the page `hot`, then `waited`
                for pace, group in zip(("hot", "waited"), found[-2:]):
                    marks[phase][pace].append(group)

    def summarise(phase):
        for reading in CMD_READINGS:
            arm_rows(scenario, machine, phase, reading, times[phase][reading])
        for pace, groups in marks[phase].items():
            names = sorted({name for group in groups for name in group})
            row(kind="mark", scenario=scenario, machine=machine, phase=phase, pace=pace, n=len(groups),
                visits=len(times[phase][CMD_READINGS[0]].get("ours-gpt", [])),
                marks={name: round(middle([g[name] for g in groups if name in g]), 3) for name in names})

    try:
        stashes = {}
        for arm in arms:
            try:
                step("open", arm=arm)
                own[arm] = Own()
                if arm.endswith("-warm") and COPY[arm] not in stashes:
                    stashes[COPY[arm]] = warm_ours(COPY[arm], site.url("/page"))
                with with_variables({"E2_MARKS": str(marks_file)} if arm == "ours-gpt" else {}):
                    with seeded(stashes[COPY[arm]] if arm.endswith("-warm") else None):
                        own[arm].open(arm)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        take_turns(scenario, machine, visit, failed, lambda: None, keep, summarise)
    finally:
        for browser in own.values():
            browser.close()
        site.__exit__(None, None, None)
    return [arm for arm in arms if not times["rest"][CMD_READINGS[0]][arm]]


# --- the script cache of a session before ----------------------------------------------------------------------------

#: the folder whose cache the next launch of ours gets, and the ms the copy of it took
SEED = {"stash": None, "copied": 0.0}
#: seconds a session lives before it ends: the caches are written after the browser has been idle and on a timer
WARM_S = (45, 30)


def copy_cache(stash, profile):
    """The cache folder and the file that says which build wrote it: without the second Firefox throws the first away."""
    shutil.copytree(Path(stash) / "startupCache", Path(profile) / "startupCache")
    shutil.copy2(Path(stash) / "compatibility.ini", Path(profile) / "compatibility.ini")


@contextlib.contextmanager
def seeded(stash):
    """The launches of ours inside the block start on a profile that has the cache of ``stash``. The copy is made after
    the client has built the command line, so the browser is started with the same arguments as on a new profile."""
    from invisible_core.juggler import connection

    name = "_spawn_windows" if WINDOWS else "_spawn_posix"
    spawn = getattr(connection, name)

    def with_cache(executable, argv, env):
        began = time.perf_counter()
        copy_cache(stash, argv[argv.index("-profile") + 1])
        SEED["copied"] = (time.perf_counter() - began) * 1000
        return spawn(executable, argv, env)

    SEED["copied"] = 0.0
    if stash is None:
        yield
        return
    setattr(connection, name, with_cache)
    try:
        yield
    finally:
        setattr(connection, name, spawn)


def keep_cache(profile, who):
    stash = Path(tempfile.mkdtemp(prefix="e2-stash-"))
    cache = Path(profile) / "startupCache"
    assert cache.is_dir() and (Path(profile) / "compatibility.ini").is_file(), "%s wrote no cache" % who
    copy_cache(profile, stash)
    return stash


def warm_ours(copy, url):
    """A session of the copy that reads a page, lives long enough to write its caches and ends; what it wrote."""
    profile = tempfile.mkdtemp(prefix="e2-warm-")
    own = Own()
    try:
        own.open("ours-" + copy, profile_dir=profile)

        def steps():
            for seconds in WARM_S:
                page = own.browser.new_page()
                page.goto(url)
                page.evaluate("performance.now()")
                threading.Event().wait(seconds)
                page.close()

        own.call(steps)
    finally:
        own.close()
    return keep_cache(profile, copy)


def said_about(scenario, machine, who, stash, port):
    """What is in a cache folder, and whether its bytes name this machine, this session or a site it read."""
    needles = {"temp": tempfile.gettempdir(), "computer": os.environ.get("COMPUTERNAME") or os.uname().nodename,
               "user": os.environ.get("USERNAME") or os.environ.get("USER") or "", "engine": os.environ.get("VARIANTS_DIR") or "",
               "site": "127.0.0.1:%d" % port, "warm": "e2-warm-", "retail": "invpw-retail-"}
    for path in sorted((Path(stash) / "startupCache").iterdir()):
        data = path.read_bytes()
        found = {label: data.count(text.encode("utf-8")) + data.count(text.encode("utf-16-le"))
                 for label, text in needles.items() if len(text) > 3}
        row(kind="cache", scenario=scenario, machine=machine, who=who, file=path.name, size=len(data),
            sha=hashlib.sha256(data).hexdigest()[:16], juggler=data.count(b"juggler"),
            found={label: n for label, n in found.items() if n})


#: what the startup cache answered since the browser started
HITS_JS = """return ["HitMemory", "HitDisk", "Miss"].map(k => Glean.startupCache.requests[k].testGetValue() || 0);"""


def used_retail(binary, stash):
    """A retail session on a new profile, or on a copy of the whole profile ``stash``; ``launch_ms`` is the time from
    the start of the process to a Marionette session, the port read every 10 ms."""
    import webfont_probe
    from _retail_reference import RETAIL_FOCUS_PREFS, RetailSession
    from _window_origin import CASES

    class Used(RetailSession):
        launch_ms = None

        def _launch(self, env, extra=()):
            if stash is not None:
                shutil.copytree(stash, self._profile, dirs_exist_ok=True)

            def soon(profile=None, timeout=120.0):
                end = time.time() + timeout
                while time.time() < end:
                    try:
                        found = re.search(r"\d+", (Path(profile) / "MarionetteActivePort").read_text("utf-8"))
                    except OSError:
                        found = None
                    if found and int(found.group()) > 0:
                        return int(found.group())
                    time.sleep(0.01)
                raise OSError("no Marionette port in %.0f s" % timeout)

            read = webfont_probe.marionette_active_port
            webfont_probe.marionette_active_port = soon
            try:
                began = time.perf_counter()
                super()._launch(env, extra)
                self.launch_ms = (time.perf_counter() - began) * 1000
            finally:
                webfont_probe.marionette_active_port = read

    return Used(binary, CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS), hidden=True)


def warm_retail(binary, url):
    """A whole profile of Mozilla's release after a session that read a page and ended."""
    from _retail_reference import RetailDriver

    stash = Path(tempfile.mkdtemp(prefix="e2-used-"))
    reference = used_retail(binary, None)
    with reference:
        driver = RetailDriver(reference)
        for seconds in WARM_S:
            driver.goto(url)
            threading.Event().wait(seconds)
        reference.quit()
        reference._marionette.close()
        reference._marionette = None
        assert (Path(reference._profile) / "startupCache").is_dir(), "the release wrote no cache"
        shutil.copytree(reference._profile, stash, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("parent.lock", "lock", ".parentlock", "MarionetteActivePort"))
    return stash


def start(scenario, machine, failed):
    """The time a browser takes to start, then to show its first page and to answer its first question."""
    import _marionette
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case
    from _retail_reference import RetailDriver, retail_executable
    from _stock_twin import PRODUCT_FOCUS_PREFS

    arms = ARMS_OF[scenario]
    site = served(case, {"/page": ANIMATED_PAGE.encode("utf-8")})
    site.__enter__()
    url = site.url("/page")
    port = int(url.split(":")[2].split("/")[0])
    times = {phase: {reading: {arm: [] for arm in arms} for reading in START_READINGS} for phase in ("fresh", "rest")}
    stashes = {}

    def visit_ours(arm):
        own, got = Own(), {}
        try:
            with seeded(stashes[COPY[arm]] if arm.endswith("-warm") else None):
                began = time.perf_counter()
                own.open(arm)
                got["launch"] = (time.perf_counter() - began) * 1000 - SEED["copied"]

            def steps():
                began = time.perf_counter()
                page = own.browser.new_context().new_page()
                page.goto(url)
                got["first_page"] = (time.perf_counter() - began) * 1000
                began = time.perf_counter()
                page.evaluate("performance.now()")
                got["first_ask"] = (time.perf_counter() - began) * 1000

            own.call(steps)
        finally:
            own.close()
        return got

    def visit_retail(arm):
        got = {}
        with used_retail(retail_executable(), stashes["retail"] if arm == "retail-used" else None) as reference:
            got["launch"] = reference.launch_ms
            driver = RetailDriver(reference)
            began = time.perf_counter()
            driver.goto(url)
            got["first_page"] = (time.perf_counter() - began) * 1000
            began = time.perf_counter()
            driver.eval("performance.now()")
            got["first_ask"] = (time.perf_counter() - began) * 1000
        return got

    def visit(arm):
        return visit_retail(arm) if arm.startswith("retail") else visit_ours(arm)

    def keep(phase, arm, got):
        for reading in START_READINGS:
            times[phase][reading][arm].append(got[reading])

    def summarise(phase):
        for reading in START_READINGS:
            arm_rows(scenario, machine, phase, reading, times[phase][reading])

    def hits(who, stash):
        """One launch a kind with Marionette, to say the cache that was put there is the cache that is read."""
        try:
            if who.startswith("retail"):
                with used_retail(retail_executable(), stash) as reference:
                    said = reference.call("chrome", "WebDriver:ExecuteScript", {"script": HITS_JS, "args": []})
            else:
                extra = _marionette.launch(dict(PRODUCT_FOCUS_PREFS))
                extra["profile_dir"] = tempfile.mkdtemp(prefix="e2-hits-")
                own = Own()
                try:
                    with seeded(stash):
                        own.open("ours-gp", **extra)
                    driver = attached(extra["profile_dir"])
                    said = driver.session.call("chrome", "WebDriver:ExecuteScript", {"script": HITS_JS, "args": []})
                finally:
                    own.close()
            said = said["value"] if isinstance(said, dict) else said
            row(kind="check", scenario=scenario, machine=machine, who=who, hit_memory_hit_disk_miss=said)
        except Exception as error:  # noqa: BLE001  a check that cannot be made does not take the times with it
            row(kind="check", scenario=scenario, machine=machine, who=who, error=type(error).__name__)

    try:
        try:
            for copy in ("bare", "gp"):
                step("warm", copy=copy)
                stashes[copy] = warm_ours(copy, url)
                said_about(scenario, machine, copy, stashes[copy], port)
            step("warm", copy="retail")
            stashes["retail"] = warm_retail(retail_executable(), url)
            said_about(scenario, machine, "retail", stashes["retail"], port)
        except Exception as error:  # noqa: BLE001
            failed.add("ours-bare-warm", error)          # an arm of UNPUBLISHED: only its type leaves
            return list(arms)
        for who, stash in (("new", None), ("warm", stashes["gp"]), ("retail-new", None), ("retail-used", stashes["retail"])):
            step("hits", who=who)
            hits(who, stash)
        take_turns(scenario, machine, visit, failed, lambda: None, keep, summarise)
    finally:
        site.__exit__(None, None, None)
    return [arm for arm in arms if not times["rest"][START_READINGS[0]][arm]]


def on_every_address(case, site):
    """The site entered on every loopback address: the frame of another site is served by 127.0.0.2."""
    def enter():
        site._server = case.LocalServer(("0.0.0.0", 0), site._handler)
        threading.Thread(target=site._server.serve_forever, daemon=True).start()
        return site

    site.__enter__ = enter
    return site


class Apart:
    """The site of ``scenario`` in a process of its own (``site_apart.py``): what the client and its server do can not hold an answer back."""

    def __init__(self, scenario):
        self.scenario, self.process, self.port = scenario, None, 0

    def __enter__(self):
        self.process = subprocess.Popen([sys.executable, str(HERE / "site_apart.py"), self.scenario], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, text=True)
        self.port = int(self.process.stdout.readline())
        return self

    def __exit__(self, *exc):
        self.process.stdin.close()
        self.process.wait(30)

    def url(self, path):
        return "http://127.0.0.1:%d%s" % (self.port, path)


#: a loaded page that does nothing but note for 6 s every stretch of its own thread held more than 3 ms
MUTE_PAGE = b"""<!doctype html><meta charset=utf-8><body><p>mute</p><script>
addEventListener("load", () => {
  const held = [], channel = new MessageChannel(), now = () => performance.timeOrigin + performance.now();
  let last = now();
  const end = last + 6000;
  channel.port1.onmessage = () => {
    const t = now();
    if (t - last > 3) held.push([t, t - last]);
    last = t;
    if (t < end) channel.port2.postMessage(0);
  };
  window.held = held;
  channel.port2.postMessage(0);
});
</script>"""


def site_of(case, scenario):
    #: "<scenario>+line": the frames, or the page of long-cold, write one console line; "+object": one with an object
    scenario, _, what = scenario.partition("+")
    written = {"": "", "line": "<script>console.log('x')</script>", "object": "<script>console.log({a:1})</script>"}[what]
    if scenario == "wopen":
        return served(case, {"/page": OPENER_PAGE.encode("utf-8"), "/popup": POPUP_PAGE.encode("utf-8")})
    if scenario == "append":
        return served(case, {"/page": APPEND_PAGE.encode("utf-8")})
    if scenario == "long-cold":
        if not written:
            return on_every_address(case, case._Site())
        assert case.PAGE.count("<body>") == 1
        page = case.PAGE.replace("<body>", "<body>" + written)
        return on_every_address(case, served(case, {"/page": page.encode("utf-8")}))
    if scenario == "lines":
        return served(case, {"/page": LINES_PAGE.encode("utf-8")})
    if scenario == "long-row":
        return on_every_address(case, case._Site())
    scenario = scenario.replace("framep-", "frame-")
    if scenario == "raf-four":
        return four_site(case, RAF_PAGE + FOUR_FRAMES)
    if scenario == "frame-four":
        assert case.PAGE.count("<body>") == 1 and "{port}" not in case.PAGE and "{k}" not in case.PAGE
        return four_site(case, case.PAGE.replace("<body>", "<body><script>const loads = [];</script>" + FOUR_FRAMES))
    if scenario == "frame-script":
        assert case.PAGE.count("<body>") == 1
        script = '<script>document.body.appendChild(document.createElement("iframe"))</script>'
        return served(case, {"/page": case.PAGE.replace("<body>", "<body>" + script).encode("utf-8")})
    if scenario == "frame-same":
        assert case.PAGE.count("<body>") == 1
        page = case.PAGE.replace("<body>", '<body><iframe src="/frame"></iframe>')
        return served(case, {"/page": page.encode("utf-8"), "/frame": b"<!doctype html><meta charset=utf-8><p>frame</p>"})
    if scenario in ("frame-cross", "frame-many", "frame-second", "frame-heard"):
        assert case.PAGE.count("<body>") == 1 and "{port}" not in case.PAGE
        frames = '<iframe src="http://127.0.0.2:{port}/frame"></iframe>' if scenario == "frame-cross" else '<iframe src="/frame"></iframe>' * 20
        page = case.PAGE.replace("<body>", "<body>" + frames)
        frame = b"<!doctype html><meta charset=utf-8><p>frame</p>" + written.encode("ascii")
        site = served(case, {"/page": page.encode("utf-8"), "/frame": frame})
        return on_every_address(case, site)
    if scenario == "nodes-new":
        from _hundred_scripts import ISOLATED, NODES_PAGE

        assert NODES_PAGE.count("i < 1000;") == 1
        return served(case, {"/page": NODES_PAGE.replace("i < 1000;", "i < 100000;").encode("utf-8")}, ISOLATED)
    return case._Site(HOT) if scenario.startswith("hot-") else case._Site()


def long_page(scenario, machine, failed):
    import _marionette
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as case
    from _hundred_scripts import PAGE_SIZE, SETTLE_S, size_as_page
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS
    from _waits import wait_until
    from _window_origin import CASES, DEADLINE_S
    from test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e import _fresh_page

    arms = ARMS_OF[scenario]
    opening = scenario == "wopen"
    same_page = scenario in ("lines", "wopen", "long-same", "hot-same", "frame-same", "frame-cross", "frame-many", "frame-second", "frame-heard", "frame-script", "framep-same", "framep-script", "append")
    appending = scenario == "append"
    nodes = scenario == "nodes-new"
    raf = scenario == "raf-four"
    lines = scenario == "lines"
    readings_of = ROW_READINGS if scenario == "long-row" else LINES_READINGS if lines else WOPEN_READINGS if opening else APPEND_READINGS if appending else NODES_READINGS if nodes else ASK_READINGS if scenario == "ask" else RAF_READINGS if raf else LONG_READINGS
    read_js = "(() => ({times: window.lines}))()" if lines else "(() => ({times: window.opened}))()" if opening else "(() => ({times: window.appended}))()" if appending else "(() => ({times: window.raf}))()" if raf else NODES_JS if nodes else case.READ_JS
    #: ms between the window and the goto of the arm
    delays = {arm: 0 if arm in ("ours-client", "retail-0s") else int(SETTLE_S * 1000) for arm in arms}
    writes = {arm: next((what for end, what in WRITES if arm.endswith(end)), "") for arm in arms}
    sites = {arm: Apart(scenario + writes[arm]) if scenario in ("frame-many", "frame-second", "frame-heard") and arm not in IN_THE_PROCESS
             else site_of(case, scenario + writes[arm]) for arm in arms}
    times = {phase: {reading: {arm: [] for arm in arms} for reading in readings_of} for phase in ("fresh", "rest")}
    pages = {}
    sizes, changes = {}, {}
    own, sessions, drivers = {}, {}, {}
    for site in sites.values():
        site.__enter__()

    def ready(page):
        done = "!!window.lines" if lines else "!!window.opened" if opening else "!!window.appended" if appending else "!!window.raf" if raf else NODES_READY_JS if nodes else "window.probe.snapshots.length >= 2"
        wait_until(lambda: page.eval(done), DEADLINE_S, lambda: page.wait_for_timeout(100))

    def launch(arm, persistent, extra_args=()):
        folder = Path(os.environ["VARIANTS_DIR"]) / COPY[arm]
        before = profiles_of(folder)
        extra = _marionette.launch(dict(PRODUCT_FOCUS_PREFS, **SCENE_PREFS.get(scenario, {})))
        extra["extra_args"] += list(extra_args)
        if persistent:
            extra["profile_dir"] = tempfile.mkdtemp(prefix="e2-profile-")
        own[arm] = Own()
        with with_variables(profiled() if PROFILE and arm != "ours-gp5n" else {}):
            own[arm].open(arm, **extra)
        if persistent:
            return extra["profile_dir"]
        if not extra_args:                  # no window at start-up: Marionette answers once there is one
            page = own[arm].call(lambda: own[arm].browser.new_context().new_page())
            drivers[arm] = PlaywrightDriver(page, None)
        wait_until(lambda: profiles_of(folder) - before, 60, lambda: threading.Event().wait(0.2))
        new = profiles_of(folder) - before
        assert len(new) == 1, "%d new profiles" % len(new)
        return new.pop()

    def release(arm, binary, package=None):
        prefs, variables = package or ({}, {})
        reference = RetailSession(binary, CASES[CASE][0], prefs=dict(RETAIL_FOCUS_PREFS, **prefs, **SCENE_PREFS.get(scenario, {})), hidden=True)
        with with_variables(variables):
            reference.__enter__()
        sessions[arm] = reference
        drivers[arm] = RetailDriver(reference)

    def client_visit(arm):
        def steps():                        # in the thread of the client of this arm
            with _fresh_page(drivers[arm]) as page:
                session, first = marionettes[arm].session, None
                if delays[arm]:
                    first = pid_of(session)
                    page.wait_for_timeout(delays[arm])
                page.goto(sites[arm].url("/page"))
                page.move(960, 540)
                ready(page)
                after = None if first is None else pid_of(session)
                return page.eval(case.READ_JS)["times"], page.eval(PAGE_SIZE), None if first is None else after != first

        return own[arm].call(steps)

    def ask_visit(arm):
        def steps():                        # in the thread of the client of this arm
            page, url, got = pages[arm], sites[arm].url("/page"), {}

            def timed(name, job):
                asked = time.perf_counter()
                job()
                got[name] = (time.perf_counter() - asked) * 1000

            timed("goto", lambda: page.goto(url))
            timed("eval1", lambda: page.evaluate("1"))
            timed("eval2", lambda: page.evaluate("1"))
            timed("goto_after_eval", lambda: page.goto(url))
            timed("click1", lambda: page.click("p"))
            timed("click2", lambda: page.click("p"))
            got["goto_eval1"] = got["goto"] + got["eval1"]
            got["goto_click1"] = got["goto_after_eval"] + got["click1"]
            return got, None, None

        return own[arm].call(steps)

    def calls_of(session):
        said = session.call("chrome", "WebDriver:ExecuteScript", {"script": FN_JS, "args": []})["value"]
        return json.loads(said) if said else {}

    def load_begins(session, arm):
        """With --profile: the counts of ours-gp5n are zeroed; the time the goto is asked, in ms."""
        if PROFILE and arm == "ours-gp5n":
            calls_of(session)
        return time.time() * 1000

    def load_ends(session, page, arm, asked, pid, which):
        """With --profile: the counts of one load of ours-gp5n, or the window of one load of a recorded arm."""
        if not PROFILE:
            return
        if arm == "ours-gp5n":
            PROFILE.setdefault("calls", {}).setdefault(which, []).append(calls_of(session))
        else:
            PROFILE["windows"][arm].append((asked, time.time() * 1000, pid, page.eval(TIMING_JS), which))

    def first_page(arm, driver):
        """frame-second: the same page opened before the measured one, and used."""
        url = sites[arm].url("/page")
        if arm in sessions:
            driver.goto(url)
            driver.session.call("content", "WebDriver:GetTitle", {})
            found = driver.session.call("content", "WebDriver:FindElement", {"using": "css selector", "value": "p"})
            element = found.get("value", found)
            driver.session.call("content", "WebDriver:ElementClick", {"id": list(element.values())[0]})
            return

        def steps():
            if arm == "ours-gp11-tab":      # a first page of its own at every turn: the one before is closed first
                if arm in spare:
                    spare[arm].close()
                spare[arm] = own[arm].browser.new_page()
            page = spare.get(arm, pages[arm])
            if arm != "ours-gp11-once" or arm not in navigated:
                page.goto(url)
                navigated.add(arm)
            page.title()
            page.click("p")

        own[arm].call(steps)

    def row_visit(arm, size):
        """long-row: three windows one after the other, each on a site never seen, all three open to the end."""
        driver = drivers[arm] if arm in sessions else marionettes[arm]
        session, opened, times_of = driver.session, [], {}

        def switch(handle):
            session.call("content", "WebDriver:SwitchToWindow", {"handle": handle, "name": handle, "focus": True})

        try:
            for at in range(3):
                opened.append(session.call("content", "WebDriver:NewWindow", {"type": "window", "focus": True})["handle"])
                switch(opened[-1])
                size_as_page(driver, size)
                if not at and delays[arm]:
                    driver.wait_for_timeout(delays[arm])
                address = sites[arm].url("/page")
                assert address.count("//127.0.0.1:") == 1
                driver.goto(address.replace("//127.0.0.1:", "//127.%d.%d.%d:" % (1 + at, 1 + turns_of[arm] // 250, 1 + turns_of[arm] % 250)))
                ready(driver)
                times_of["load%d" % (at + 1)] = driver.eval(case.READ_JS)["times"]["load"]
            inner = driver.eval(PAGE_SIZE)
        finally:
            for handle in reversed(opened):
                switch(handle)
                switch(case._handles(session.call("content", "WebDriver:CloseWindow", {}))[0])
        return times_of, inner, None

    def marionette_visit(arm, size):
        driver = drivers[arm] if arm in sessions else marionettes[arm]
        session = driver.session
        if scenario == "frame-second":
            first_page(arm, driver)
        with case._new_window(driver) as page:
            size_as_page(page, size)
            first = None
            if delays[arm]:
                if not same_page:
                    first = pid_of(session)
                page.wait_for_timeout(delays[arm])
            if same_page:
                before = load_begins(session, arm)
                page.goto(sites[arm].url("/page"))
                ready(page)
                first = pid_of(session)
                load_ends(session, page, arm, before, first, "first")
            asked = load_begins(session, arm)
            address = sites[arm].url("/page?k=%d" % turns_of[arm] if scenario in FOUR else "/page")
            if scenario == "long-cold":         # a site this browser never saw: its process is launched now
                assert address.count("//127.0.0.1:") == 1
                address = address.replace("//127.0.0.1:", "//127.1.%d.%d:" % (1 + turns_of[arm] // 250, 1 + turns_of[arm] % 250))
            spent = time.process_time()
            page.goto(address)
            ready(page)
            harness[arm] = (time.process_time() - spent) * 1000
            load_ends(session, page, arm, asked, pid_of(session), "second")
            after = None if first is None else pid_of(session)
            readings = page.eval(read_js)["times"]
            said = session.call("chrome", "WebDriver:ExecuteScript", {"script": ACTORS_JS, "args": []})["value"]
            made, total = json.loads(said)
            actors[arm][0] += made
            actors[arm][1] += total
            try:    # after the measured load: it only says where a cost that grows from visit to visit sits
                said = session.call("chrome", "WebDriver:ExecuteScript", {"script": PROC_JS, "args": []})["value"]
                seen_now[arm] = json.loads(said)
            except Exception as error:  # noqa: BLE001
                seen_now[arm] = None
                step("proc", arm=arm, error=type(error).__name__)
            return readings, page.eval(PAGE_SIZE), None if first is None else after != first

    def born_rows(arm):
        """frame-many, after the timed visits: how many actors of the driver one goto of the page makes in the process
        of that page. One visit more, as the timed ones (a new window, a first goto, the goto again); no time is kept.
        ``born`` is None when the goto moved the tab to another process: the two numbers are then of two counters."""
        driver = drivers[arm] if arm in sessions else marionettes[arm]
        session = driver.session

        def last():
            return json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": BORN_JS, "args": []})["value"])

        with case._new_window(driver) as page:
            size_as_page(page, size)
            if delays[arm]:
                page.wait_for_timeout(delays[arm])
            seen = [last()]
            for _ in range(2):
                page.goto(sites[arm].url("/page"))
                ready(page)
                seen.append(last())
        for load, (was, now) in zip(("first", "second"), zip(seen, seen[1:])):
            same = was[1] == now[1]
            row(kind="check", scenario=scenario, machine=machine, arm=arm, load=load,
                born=now[0] - was[0] - 1 if same and was[0] >= 0 and now[0] >= 0 else None,
                same_process=same, numbers=[was[0], now[0]], said=[was[2], now[2]])
        if any(said[0] < 0 for said in seen):
            RED.append("born")

    def silent_rows(arm):
        """long-cold, after the timed visits: the first command a client gives a page of a process just launched that says
        nothing. The page notes the stretches its thread was held; a row says the longest one before the command, during
        the first and during a second one (ms, 0 none over 3 ms), and how long the two commands took."""
        driver = marionettes[arm]
        case_site = on_every_address(case, served(case, {"/mute": MUTE_PAGE}))
        case_site.__enter__()
        try:
            for visit_ in range(1 if SMOKE else 5):
                address = case_site.url("/mute")
                assert address.count("//127.0.0.1:") == 1
                address = address.replace("//127.0.0.1:", "//127.3.%d.%d:" % (1 + visit_, 1 + arms.index(arm)))
                with case._new_window(driver) as page:
                    size_as_page(page, size)
                    page.goto(address)
                    wait_until(lambda: page.eval("!!window.held"), DEADLINE_S, lambda: page.wait_for_timeout(100))
                    page.wait_for_timeout(1000)

                    def asked():
                        pages[arm].evaluate("0")
                        target = [p for p in pages[arm].context.pages if p.url == address]
                        assert len(target) == 1, len(target)
                        times = []
                        for _ in range(2):
                            before = time.time() * 1000
                            target[0].evaluate("1")
                            times.append((before, time.time() * 1000))
                            threading.Event().wait(0.3)
                        return times

                    (t0, t1), (t2, t3) = own[arm].call(asked)
                    held = page.eval("window.held")
                longest = lambda low, high: round(max([gap for at, gap in held if low <= at <= high] or [0]), 1)
                row(kind="check", scenario=scenario, machine=machine, arm=arm, silent="gap", rest=longest(t0 - 900, t0 - 10),
                    first=longest(t0, t1 + 50), second=longest(t2, t3 + 50), took=[round(t1 - t0, 1), round(t3 - t2, 1)])
        finally:
            case_site.__exit__(None, None, None)

    servers, heard = {}, {arm: collections.Counter() for arm in arms}

    def hear(context, arm):
        def counting(event):
            return lambda said: heard[arm].update([event])

        for event in DECLARES[arm]:
            context.on(event, counting(event))

    walked.watch()
    marionettes, size, shape, red = {}, None, None, False
    seen_now, procs = {}, {}
    harness, spends = {}, {}
    spare, navigated = {}, set()     # frame-second: the first pages that are not the window's own
    try:
        if PROFILE:
            PROFILE["windows"] = {arm: [] for arm in arms}
        for arm in arms:                    # the first arm of ours gives the size every window is sized to
            if arm not in ATTACHED:
                continue
            try:
                persistent = True
                before_it = len(walked.SERVERS)
                if arm == "ours-gp15-rem":
                    from invisible_playwright._juggler.server import JugglerServer

                    usual = JugglerServer.pages_always_hear
                    JugglerServer.pages_always_hear = REMOTE
                    try:
                        profile = launch(arm, persistent)
                        walked.SERVERS[-1].pages_always_hear = REMOTE
                    finally:
                        JugglerServer.pages_always_hear = usual
                else:
                    profile = launch(arm, persistent)
                if arm in LISTENED:
                    assert len(walked.SERVERS) == before_it + 1, len(walked.SERVERS) - before_it
                    servers[arm] = walked.SERVERS[-1]
                    # each server keeps its own: a declaration it handles late (it is sent without an answer) does
                    # not read the class attribute while the remote arm is being launched
                    servers[arm].pages_always_hear = REMOTE if arm == "ours-gp15-rem" else frozenset()
                if arm == "ours-b-walk":
                    assert len(walked.SERVERS) == before_it + 1, len(walked.SERVERS) - before_it
                    walked.as_published(walked.SERVERS[-1])
                # NewSession is answered only once a window exists, and the engine starts with none (-silent). The first
                # window stays open, as the one Mozilla's release holds: the session asks NewWindow from it.
                page = own[arm].call(own[arm].browser.new_page) if persistent else drivers[arm].page
                marionettes[arm] = attached(profile)
                pages[arm] = page
                if arm in DECLARES:
                    own[arm].call(lambda: hear(page.context, arm))
                if arm.endswith("-init"):
                    own[arm].call(lambda: page.context.add_init_script("void 0"))
                if arm == "ours-ba":
                    marionettes[arm].session.call("chrome", "WebDriver:ExecuteScript", {"script": HEAR_SWEEPS_JS, "args": []})
                if arm == "ours-pf":
                    marionettes[arm].session.call("chrome", "WebDriver:ExecuteScript", {"script": HEAR_PIECES_JS, "args": []})
                if size is None:
                    size = own[arm].call(lambda: page.evaluate("[innerWidth, innerHeight]"))
                    shape = own[arm].call(lambda: page.evaluate("[outerWidth, outerHeight]"))
                if arm in ("ours-gpm", "ours-gp5mute"):
                    marionettes[arm].session.call("chrome", "WebDriver:ExecuteScript", {"script": MUTE_JS, "args": []})
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)
        row(kind="note", scenario=scenario, machine=machine, size=size, outer=shape)
        package = None
        if "engine-prefs" in arms:
            try:
                package = of_the_package("b")   # read while the browser of ours is the only one of its copy
                row(kind="note", scenario=scenario, machine=machine, preferences=len(package[0]), variables=len(package[1]))
            except Exception as error:  # noqa: BLE001
                failed.add("engine-prefs", error)
        for arm in arms:
            try:
                if arm in failed.arms:
                    continue
                if arm in ("ours-bare", "ours-unattached") or arm.startswith("bare-"):
                    marionettes[arm] = attached(launch(arm, False, on_the_command_line("about:blank", shape)))
                elif arm == "engine":
                    release(arm, binary_of("b"))
                elif arm == "engine-prefs":
                    release(arm, binary_of("b"), package)
                elif arm == "retail-rw":
                    release(arm, str(Path(os.environ["VARIANTS_DIR"]) / "retail-rw" / Path(retail_executable()).name))
                elif arm.startswith("retail"):
                    release(arm, retail_executable(), ({}, profiled()) if PROFILE else None)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        turns_of = dict.fromkeys(arms, 0)
        actors = {arm: [0, 0] for arm in arms}

        def visit(arm):
            turns_of[arm] += 1
            if scenario == "ask":
                return ask_visit(arm)
            if arm.startswith("ours-client"):
                return client_visit(arm)
            got = row_visit(arm, size) if scenario == "long-row" else marionette_visit(arm, size)
            if arm in LISTENED:     # the client takes in what it was told, after the measured load
                own[arm].call(lambda: pages[arm].evaluate("0"))
            return got

        def keep(phase, arm, got):
            times_of, sizes[arm], changed = got
            if "load" in times_of:
                times_of["after_dcl"] = times_of["load"] - times_of["dom_content_loaded"]
            for reading in readings_of:
                times[phase][reading][arm].append(times_of[reading])
            if arm in seen_now:
                procs.setdefault((phase, arm), []).append(seen_now.pop(arm))
            if arm in harness:
                spends.setdefault((phase, arm), []).append(harness.pop(arm))
            if changed is not None:
                changes.setdefault((phase, len(times[phase][readings_of[0]][arm])), {})[arm] = changed

        counted = [0]
        visits_counted = dict.fromkeys(arms, 0)

        def counts_of(arm):
            said = marionettes[arm].session.call("chrome", "WebDriver:ExecuteScript", {"script": COUNTS_JS, "args": []})["value"]
            return json.loads(said) if said else {}

        counted_arms = [arm for arm in arms if arm in marionettes and COPY.get(arm) in COUNTED]
        for arm in counted_arms:            # what the launch did is not of the visits
            try:
                counts_of(arm)
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        def summarise(phase):
            for reading in readings_of:
                arm_rows(scenario, machine, phase, reading, times[phase][reading])
            for (at, arm), values in procs.items():
                if at != phase:
                    continue
                for column, name in enumerate(PROC_COLUMNS):
                    row(kind="raw", scenario=scenario, machine=machine, phase=phase, arm=arm, reading=name,
                        values=[None if v is None else v[column] for v in values])
            for (at, arm), values in spends.items():
                if at == phase:
                    row(kind="raw", scenario=scenario, machine=machine, phase=phase, arm=arm, reading="harness_cpu", values=[round(v, 1) for v in values])
            if "ours-pf" in marionettes and "ours-pf" not in failed.arms:
                visits, counted[0] = turns_of["ours-pf"] - counted[0], turns_of["ours-pf"]
                pieces_rows(marionettes["ours-pf"].session, scenario, machine, phase, visits, failed)
            for arm in counted_arms:
                if arm in failed.arms:
                    continue
                visits, visits_counted[arm] = turns_of[arm] - visits_counted[arm], turns_of[arm]
                try:
                    row(kind="count", scenario=scenario, machine=machine, phase=phase, arm=arm, visits=visits,
                        counts=counts_of(arm))
                except Exception as error:  # noqa: BLE001
                    failed.add(arm, error)

        take_turns(scenario, machine, visit, failed, lambda: None, keep, summarise)
        row(kind="note", scenario=scenario, machine=machine, inner=sizes, served=turns_of)
        if scenario in ("frame-many", "frame-heard"):
            for arm in arms:
                if arm in marionettes and arm not in failed.arms and COPY.get(arm):
                    try:
                        born_rows(arm)
                    except Exception as error:  # noqa: BLE001
                        row(kind="error", scenario=scenario, machine=machine, arm=arm, where="born", error=type(error).__name__)
                        RED.append("born")
        if scenario == "long-cold":
            for arm in ("ours", "ours-form3", "ours-form3j", "ours-form3k"):
                if arm in marionettes and arm not in failed.arms:
                    try:
                        silent_rows(arm)
                    except Exception as error:  # noqa: BLE001
                        row(kind="error", scenario=scenario, machine=machine, arm=arm, where="silent", error=type(error).__name__)
                        RED.append("silent")
        for arm, server in servers.items():     # the premise of the arms: what each one listens for, and hears
            if arm in failed.arms:
                continue
            listened = set()
            for dispatcher in list(server._objects.values()):
                if dispatcher.TYPE == "BrowserContext":
                    listened |= dispatcher.listened
            row(kind="check", scenario=scenario, machine=machine, arm=arm, listened=sorted(listened), heard=dict(heard[arm]))
            wanted = LISTENED[arm]
            every = {"console", "pageError", "webSocket", "networkIdle", "request", "response"}
            writers = ("-cpl", "-cpo", "-cp") if scenario == "lines" else ("-cpl", "-cpo")
            if listened & every != wanted or (arm.endswith(writers) and not heard[arm]["console"]):
                RED.append("listened")
        for arm, (made, total) in actors.items():
            if total:
                row(kind="check", scenario=scenario, machine=machine, arm=arm, with_actor=made, documents=total)
        for arm in arms:    # nothing is asked of the page of the twenty frames: with gp10 no document of it has an actor
            made, total = actors[arm]
            if scenario != "frame-many" or not COPY.get(arm):
                continue
            if arm.startswith(("ours-gp10", "ours-gp11", "ours-gp13")) or arm in ("ours-gp14", "ours-gp15", "ours-gp15-cp", "ours-gp15-rem", "ours-gp16", "ours-gp16-cp", "ours-gp17", "ours-gp17-l", "ours-gp17-cpl", "ours-gp17nb", "ours-gp17nt", "ours-gp17nc", "ours-gp17ns", "ours-gp17ntb", "ours-gp17ntbc", "ours-gp22nt",
                                                                                    "ours-gp22ntd", "ours-gp22ntds", "ours-gp22ntdsw", "ours-gp22ntdswa", "ours-form2", "ours-form2nt",
                                                                                    "ours-gp14nn", "ours-gp17ntx", "ours-gp17ntnc", "ours-gp17ntnr", "ours-form3", "ours-form3j", "ours-form3k"):
                wrong = made or not total           # nothing said, nothing made: declared or not
            elif arm in ("ours-gp15-cpl", "ours-gp16-cpl", "ours-gp17-cpo"):            # the frames write: the page's own document has them, and serves all
                wrong = not total or made * 21 != total
            else:
                continue
            if wrong:
                RED.append("actor")
        if "ours-ba" in marionettes and "ours-ba" not in failed.arms:
            said = marionettes["ours-ba"].session.call("chrome", "WebDriver:ExecuteScript", {"script": SWEEPS_JS, "args": []})
            row(kind="check", scenario=scenario, machine=machine, arm="ours-ba", swept=said["value"])
            if not said["value"]:
                RED.append("sweep")
        red = process_rows(scenario, machine, changes)
        if PROFILE:
            dump_profiles(scenario, machine, dict({arm: drivers[arm] for arm in sessions}, **marionettes), failed)
    finally:
        for driver in marionettes.values():
            driver.session._marionette.close()
        for reference in sessions.values():
            try:
                reference.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                row(kind="error", scenario=scenario, machine=machine, arm="close", error=type(error).__name__)
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.__exit__(None, None, None)
    if PROFILE:
        profile_report(scenario, machine, arms, failed)
    if red:
        RED.append("process")
    return [arm for arm in arms if not times["rest"][readings_of[0]][arm]]


# --- the table ----------------------------------------------------------------------------------------------------

#: part of the time -> the two arms whose difference it is
PARTS = (
    ("2-1 the rewrite of omni.ja, release", "retail-rw", "retail"),
    ("3-1 engine without driver - release", "engine", "retail"),
    ("3-2 engine without driver - rewritten", "engine", "retail-rw"),
    ("4-3 the preferences of the package", "engine-prefs", "engine"),
    ("5-4 the driver in the parent", "ours-bare", "engine-prefs"),
    ("6-5 the form gp", "ours-gp", "ours-bare"),
    ("6 the page session and the target", "ours-bare", "bare-nb"),
    ("7 the page session alone", "ours-bare", "bare-nh"),
    ("8 the target without a session", "bare-nh", "bare-nb"),
    ("9 the announcement of the frames", "ours-bare", "bare-fl"),
    ("10 the writes on the BrowsingContext", "ours-bare", "bare-ov"),
    ("the driver in the parent - release", "ours-bare", "retail"),
    ("gp - release", "ours-gp", "retail"),
    ("piece 2 alone - gp", "ours-gp2", "ours-gp"),
    ("piece 1 on top of piece 2", "ours-gp12", "ours-gp2"),
    ("pieces 1 and 2 - gp", "ours-gp12", "ours-gp"),
    ("TOTAL gp2 - release", "ours-gp2", "retail"),
    ("gp2 - today", "ours-gp2", "ours-b"),
    ("DCL of the main and names on gp2", "ours-gp3", "ours-gp2"),
    ("no drain when free on gp3", "ours-gp3n", "ours-gp3"),
    ("DCL of every document on gp3", "ours-gp4", "ours-gp3"),
    ("TOTAL gp3 - release", "ours-gp3", "retail"),
    ("TOTAL gp3n - release", "ours-gp3n", "retail"),
    ("TOTAL gp4 - release", "ours-gp4", "retail"),
    ("gp3 - today", "ours-gp3", "ours-b"),
    ("TOTAL gp10 - release", "ours-gp10", "retail"),
    ("gp10 - today", "ours-gp10", "ours-b"),
    ("TOTAL gp10nd - release", "ours-gp10nd", "retail"),
    ("what the wait of the events of the frames is worth (gp10 - gp10nd)", "ours-gp10", "ours-gp10nd"),
    ("TOTAL gp10c - release", "ours-gp10c", "retail"),
    ("TOTAL gp11 - release", "ours-gp11", "retail"),
    ("TOTAL gp11n3 - release", "ours-gp11n3", "retail"),
    ("the pieces of gp11 (gp11 - gp10c)", "ours-gp11", "ours-gp10c"),
    ("what piece 3 is worth (gp11 - gp11n3)", "ours-gp11", "ours-gp11n3"),
    ("TOTAL gp11nb - release", "ours-gp11nb", "retail"),
    ("TOTAL gp11nn - release", "ours-gp11nn", "retail"),
    ("TOTAL gp14 - release", "ours-gp14", "retail"),
    ("TOTAL gp15 - release", "ours-gp15", "retail"),
    ("TOTAL gp15 console and pageerror - release", "ours-gp15-cp", "retail"),
    ("TOTAL gp15 remote declarations - release", "ours-gp15-rem", "retail"),
    ("TOTAL gp15 every frame writes - release", "ours-gp15-cpl", "retail"),
    ("gp15 - gp14", "ours-gp15", "ours-gp14"),
    ("console and pageerror listened (gp15-cp - gp15)", "ours-gp15-cp", "ours-gp15"),
    ("every frame writes (gp15-cpl - gp15-cp)", "ours-gp15-cpl", "ours-gp15-cp"),
    ("TOTAL gp17 - release", "ours-gp17", "retail"),
    ("TOTAL gp17 tap off - release", "ours-gp17nt", "retail"),
    ("TOTAL gp17 no WebNavigation - release", "ours-gp17nc", "retail"),
    ("TOTAL gp17 no pagehide - release", "ours-gp17ns", "retail"),
    ("the tap (gp17 - gp17nt)", "ours-gp17", "ours-gp17nt"),
    ("WebNavigation (gp17 - gp17nc)", "ours-gp17", "ours-gp17nc"),
    ("pagehide (gp17 - gp17ns)", "ours-gp17", "ours-gp17ns"),
    ("gp17 - gp13nn", "ours-gp17", "ours-gp13nn"),
    ("gp17 tap off - gp13nn", "ours-gp17nt", "ours-gp13nn"),
    ("TOTAL gp17 tap off with B - release", "ours-gp17ntb", "retail"),
    ("B (gp17ntb - gp17nt)", "ours-gp17ntb", "ours-gp17nt"),
    ("WebNavigation on top of B (gp17ntb - gp17ntbc)", "ours-gp17ntb", "ours-gp17ntbc"),
    ("gp17 tap off with B - gp13nn", "ours-gp17ntb", "ours-gp13nn"),
    ("TOTAL gp22 tap off - release", "ours-gp22nt", "retail"),
    ("gp22 - gp17 (gp22nt - gp17nt)", "ours-gp22nt", "ours-gp17nt"),
    ("popups apart (gp14nn - gp13nn)", "ours-gp14nn", "ours-gp13nn"),
    ("the rest of gp17 (gp17ntx - gp14nn)", "ours-gp17ntx", "ours-gp14nn"),
    ("step end of document (gp17ntnc - gp17ntx)", "ours-gp17ntnc", "ours-gp17ntx"),
    ("step WebNavigation (gp17nt - gp17ntnc)", "ours-gp17nt", "ours-gp17ntnc"),
    ("the reading (gp17nt - gp17ntnr)", "ours-gp17nt", "ours-gp17ntnr"),
    ("TOTAL gp14 tap off - release", "ours-gp14nn", "retail"),
    ("TOTAL gp17 tap off, neither - release", "ours-gp17ntx", "retail"),
    ("TOTAL gp17 tap off no WebNavigation - release", "ours-gp17ntnc", "retail"),
    ("TOTAL gp17 tap off no reading - release", "ours-gp17ntnr", "retail"),
    ("TOTAL gp17 line nobody listens to - release", "ours-gp17-l", "retail"),
    ("TOTAL gp17 line heard - release", "ours-gp17-cpl", "retail"),
    ("TOTAL gp17 object heard - release", "ours-gp17-cpo", "retail"),
    ("TOTAL gp17 console and pageerror - release", "ours-gp17-cp", "retail"),
    ("TOTAL gp17nb - release", "ours-gp17nb", "retail"),
    ("a line heard (gp17-cpl - gp17)", "ours-gp17-cpl", "ours-gp17"),
    ("the answers held and the bodies (gp17 - gp17nb)", "ours-gp17", "ours-gp17nb"),
    ("TOTAL b - release", "ours-b", "retail"),
    ("b with a line - release with a line", "ours-b-l", "retail-l"),
    ("gp17 with a line - release with a line", "ours-gp17-l", "retail-l"),
    ("gp17 - b", "ours-gp17", "ours-b"),
    ("TOTAL gp16 - release", "ours-gp16", "retail"),
    ("TOTAL gp16 console and pageerror - release", "ours-gp16-cp", "retail"),
    ("TOTAL gp16 every frame writes - release", "ours-gp16-cpl", "retail"),
    ("gp16 - gp14", "ours-gp16", "ours-gp14"),
    ("console and pageerror listened (gp16-cp - gp16)", "ours-gp16-cp", "ours-gp16"),
    ("every frame writes (gp16-cpl - gp16-cp)", "ours-gp16-cpl", "ours-gp16-cp"),
    ("TOTAL gp13 - release", "ours-gp13", "retail"),
    ("TOTAL gp13nn - release", "ours-gp13nn", "retail"),
    ("what the network tap is worth (gp13 - gp13nn)", "ours-gp13", "ours-gp13nn"),
    ("what putting off the events of the frames is worth (gp13nn - gp11nn)", "ours-gp13nn", "ours-gp11nn"),
    ("what keeping the content is worth (gp11 - gp11nb)", "ours-gp11", "ours-gp11nb"),
    ("what the network tap is worth (gp11 - gp11nn)", "ours-gp11", "ours-gp11nn"),
    ("TOTAL gp7 - release", "ours-gp7", "retail"),
    ("TOTAL gp7ab - release", "ours-gp7ab", "retail"),
    ("gp7 - today", "ours-gp7", "ours-b"),
    ("without the explicit about:blank (gp7ab - gp7)", "ours-gp7ab", "ours-gp7"),
    ("TOTAL gp5 - release", "ours-gp5", "retail"),
    ("TOTAL gp5np - release", "ours-gp5np", "retail"),
    ("the proxy filter in JavaScript", "ours-gp5", "ours-gp5np"),
    ("gp5 - today", "ours-gp5", "ours-b"),
    ("the writes on the BrowsingContext in gp5", "ours-gp5", "ours-gp5bc"),
    ("the network notes of the frames below in gp5", "ours-gp5", "ours-gp5net"),
    ("the pipe and its client in gp5 (gp5 - muted)", "ours-gp5", "ours-gp5mute"),
    ("gp5 - no actors", "ours-gp5", "ours-bare"),
    ("TOTAL gp5bc - release", "ours-gp5bc", "retail"),
    ("TOTAL gp5net - release", "ours-gp5net", "retail"),
    ("TOTAL gp5mute - release", "ours-gp5mute", "retail"),
    ("gp5np - today", "ours-gp5np", "ours-b"),
    ("TOTAL gp12 - release", "ours-gp12", "retail"),
    ("without target and session - release", "bare-nb", "retail"),
    ("cache of a session before, no actors", "ours-bare-warm", "ours-bare"),
    ("cache of a session before, parent-only", "ours-gp-warm", "ours-gp"),
    ("cache of a session before, today", "ours-b-warm", "ours-b"),
    ("Mozilla's release, used - new profile", "retail-used", "retail"),
    ("parent-only - today, both with cache", "ours-gp-warm", "ours-b-warm"),
    ("listener narrowed - parent-only", "ours-gpn", "ours-gp"),
    ("pipe and client (gpn - muted)", "ours-gpn", "ours-gpm"),
    ("muted - without listener", "ours-gpm", "ours-gpq"),
    ("one pass, one write - narrowed", "ours-gpa", "ours-gpn"),
    ("one pass, one write - no actors", "ours-gpa", "ours-bare"),
    ("modules early - parent-only", "ours-gpl", "ours-gp"),
    ("marks - parent-only", "ours-gpt", "ours-gp"),
    ("parent-only - no actors", "ours-gp", "ours-bare"),
    ("parent without listener - no actors", "ours-gpq", "ours-bare"),
    ("the listener of the parent", "ours-gp", "ours-gpq"),
    ("today - no actors", "ours-b", "ours-bare"),
    ("parent-only - today", "ours-gp", "ours-b"),
    ("package without actors - retail", "ours-bare", "retail"),
    ("TOTAL parent-only - retail", "ours-gp", "retail"),
    ("TOTAL today - retail", "ours-b", "retail"),
)

def report(folder):
    cells, others, pieces = {}, [], {}
    counts, marks = {}, {}
    for path in sorted(Path(folder).rglob("probe.log")):
        for line in path.read_text("utf-8", "replace").splitlines():
            if not line.startswith("TRIAL "):
                continue
            item = json.loads(line[6:])
            if "scenario" not in item:
                continue
            if item["kind"] == "arm":
                key = (item["scenario"], item["reading"], item["phase"], item["leg"])
                cells.setdefault(key, {}).setdefault(item["machine"], {})[item["arm"]] = item["middle"]
            elif item["kind"] == "count":
                key = (item["scenario"], item["phase"], item["arm"])
                counts.setdefault(key, []).append(item)
            elif item["kind"] == "mark":
                marks.setdefault((item["phase"], item["pace"]), []).append(item)
            elif item["kind"] == "piece":
                key = (item["scenario"], item["phase"], item["label"])
                pieces.setdefault(key, []).append(item)
            elif item["kind"] in ("error", "note", "process", "check", "cache", "coverage", "profile", "handler", "self", "step"):
                others.append(item)
    for key, machines in sorted(cells.items()):
        print("== %s %s %s %s" % key)
        arms = {arm: [m[arm] for m in machines.values() if arm in m] for arm in ARMS_OF[key[0]]}
        print("   ms, mean of the machines: " + ", ".join("%s %.2f" % (arm, statistics.fmean(v)) for arm, v in arms.items() if v))
        for name, a, b in PARTS:
            pairs = [m[a] - m[b] for m in machines.values() if a in m and b in m]
            if pairs:
                base = statistics.fmean(m[b] for m in machines.values() if a in m and b in m)
                share = "%+.1f%%" % (100 * statistics.fmean(pairs) / base) if base else "-"
                print("   PART %-36s %+8.2f ms %8s  (%s - %s; machines %s)" % (
                    name, statistics.fmean(pairs), share, a, b, ", ".join("%+.2f" % v for v in pairs)))
    for key, found in sorted(pieces.items()):
        print("PIECE %s %s %-4s" % key + " per visit %.3f ms, each %.3f ms (high %.3f), n %d in %d visits" % (
            statistics.fmean(f["per_visit"] for f in found), statistics.fmean(f["middle"] for f in found),
            statistics.fmean(f["high"] for f in found), sum(f["n"] for f in found), sum(f["visits"] for f in found)))
    for key, found in sorted(counts.items()):
        visits = sum(f["visits"] for f in found)
        names = sorted({name for f in found for name in f["counts"]})
        if visits:
            print("COUNT %s %s %s per visit, %d visits: " % (*key, visits) + ", ".join(
                "%s %.2f" % (name, sum(f["counts"].get(name, 0) for f in found) / visits) for name in names))
    for key, found in sorted(marks.items()):
        names = {name for f in found for name in f["marks"]}
        at = {name: [f["marks"][name] for f in found if name in f["marks"]] for name in names}
        print("MARKS cmd-new %s %s: %d commands of %d visits, ms from the message, mean of the machines (machines)" % (
            *key, sum(f["n"] for f in found), sum(f["visits"] for f in found)))
        for name in sorted(names, key=lambda name: statistics.fmean(at[name])):
            print("MARK %s %s %8.2f (%d) %s" % (*key, statistics.fmean(at[name]), len(at[name]), name))
    for item in others:
        print(item["kind"], json.dumps(item, separators=(",", ":"))[:600])


SCENARIOS = {"long-cold": long_page, "f290-new": f290, "f290-warm": f290, "f290p-new": f290, "f290p-warm": f290, "long-same": long_page, "hot-same": long_page, "frame-same": long_page, "frame-script": long_page, "frame-cross": long_page, "frame-many": long_page, "frame-second": long_page, "frame-heard": long_page, "long-row": long_page, "framep-same": long_page, "framep-script": long_page, "append": long_page, "frame-four": long_page, "raf-four": long_page, "init-new": first_document, "cmd-new": first_command, "start": start, "nodes-new": long_page, "ask": long_page, "wopen": long_page, "lines": long_page}
#: what made the run red besides an arm with no reading
RED = []


def main():
    global SMOKE, PROFILE, REST_S
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report", default="")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    SMOKE = args.smoke
    if os.environ.get("E2_STACKS"):   # file names, lines and function names of every thread, no values and no sources
        # the watchdog of the core, not faulthandler: its dump without the GIL killed one job of run 52672104424
        from invisible_core.testing import stack_watchdog

        stack_watchdog.arm("probe", 420, file=open(os.environ["E2_STACKS"], "a"), announce=False)
    if args.profile:
        ARMS_OF["frame-many"], TURNS["frame-many"], REST_S = PROFILE_ARMS, (6, 6), 5
    if args.profile or args.scenario in ("long-profile", "hot-profile"):
        PROFILE = {"folder": tempfile.mkdtemp(prefix="e1-profile-"), "windows": {}}
        from invisible_core import environment

        # the package keeps the MOZ_ variables of the machine out of the engine's environment: those of the measure pass
        environment.FAMILIES_PASSED = tuple(environment.FAMILIES_PASSED) + tuple(profiled())
    failed = Failed(args.scenario, args.machine)
    try:
        without = SCENARIOS[args.scenario](args.scenario, args.machine, failed)
    except BaseException as error:  # noqa: BLE001
        row(kind="error", scenario=args.scenario, machine=args.machine, arm="all", error=type(error).__name__)
        without = ["all"]
    row(kind="note", scenario=args.scenario, machine=args.machine, arms_without_a_number=without, arms_failed=sorted(failed.arms), red=RED)
    sys.stdout.flush()
    red = [arm for arm in set(without) | set(failed.arms) if arm not in LIMIT_ARMS]
    os._exit(1 if red or RED else 0)


if __name__ == "__main__":
    main()

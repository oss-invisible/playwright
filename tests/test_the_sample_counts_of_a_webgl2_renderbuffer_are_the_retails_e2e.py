"""A WebGL2 page reads the multisample counts of a renderbuffer as retail Firefox 159 on Windows gives them, for the GPU the session declares (e2e, every OS).

WHAT A PAGE READS. For every renderbuffer format, ``getInternalformatParameter(RENDERBUFFER, f, SAMPLES)`` (the list), ``renderbufferStorageMultisample(n)`` and its error,
``getRenderbufferParameter(RENDERBUFFER_SAMPLES)`` (what the storage reads back), and, with that renderbuffer attached to the bound framebuffer, ``getParameter(SAMPLES)`` and
``getParameter(SAMPLE_BUFFERS)``; and ``getParameter(MAX_SAMPLES)``. Until the series carried these, the engine answered with the host's own GL (a Mesa on a Linux runner, a Direct3D adapter on a
Windows one): a list that stops where the host stops, and a ``RENDERBUFFER_SAMPLES`` that is the host's count, not the declared GPU's, while ``MAX_SAMPLES`` said the declared one. A site that asks
both reads a machine that cannot be.

WHERE THE EXPECTED VALUES COME FROM (nothing is typed). ``tests/data/webgl_sample_counts/summary.json`` is the table that ``summarize.py`` of the study repository wrote from two launches of
retail Firefox 159.0.1 (BuildID 20261102144711, ``libGLESv2.dll`` sha256 eaae55c1b0039e9b34263f33d9f140c672a2ca470a95a1ae6859988c8ecbecc8) on an Intel GPU whose ``MAX_SAMPLES`` is 8: its sha256
and the sha256 of the page and of the script that made it are in ``tests/data/webgl_sample_counts/sources.json``, and a test below holds the file to them. The capture has one GPU; the persona declares
a power of two from 4 to 32. ``_webgl_sample_counts.formula`` writes the capture's own text for a class of format and a ``MAX_SAMPLES`` by the rule of ANGLE's D3D11 renderer (the code retail runs), and the
capture is the test of the formula: at 8 it gives every group of the capture letter for letter. A page that reads ``MAX_SAMPLES`` 4, 8 or 16 must then read, for each format, the text the formula
writes for that number, and for a format the retail does not list (SRGB8, RGB16F, RGB32F, RGB16, the unsized DEPTH_STENCIL) the capture's own text: Mozilla's validation, which the engine leaves as it is.

THE FORMATS WITHOUT A SIZE. ``RGB`` and ``RGBA`` are passed by Mozilla to the graphics layer (``WebGL2ContextRenderbuffers.cpp:22-38``), so the list and the ``getError()`` right after it are the host's
unless the engine answers: retail answers the list of the sized colour formats and ``NO_ERROR``; ``DEPTH_STENCIL`` an empty list and one ``INVALID_ENUM``, whatever ``MAX_SAMPLES`` is. The second capture
(``tests/data/webgl_sample_counts/unsized/``, same retail build and GPU, held to its sha256 by ``unsized/sources.json``) is the source; ``unsized_formula`` writes the pair for a ``MAX_SAMPLES`` and the capture
is its test.

THE DECLARATION. Each case launches one session whose persona is the core's for the seed with the one entry ``MAX_SAMPLES`` of its ``int_params`` changed (``_webgl_sample_counts.declared``): 4, 8 and 16, one
launch each, and every reading below is made in it. The host's own counts are not those numbers on a runner, and no case may read them: a test of each launch is red when ``MAX_SAMPLES`` itself is not
the declared one in any of the five ways, because then nothing else of that launch says anything about the declaration.

WHERE A PAGE READS. The top document on three contexts of the capture (default attributes with no extension, with every extension, ``antialias: false``); an ``OffscreenCanvas`` on the page's thread;
a dedicated Worker; and a document on ANOTHER SITE (``127.0.0.2`` under a top on ``127.0.0.1``, with site isolation), on its own canvas and in a Worker of its own. Each of these is born in a different part
of the engine (the document's context, the worker's, the other process's), and a road that is missing gives the page the host's list in that place only: the five readings are each compared with the
expected text, and a format is named with the way that read it.

THE EXTENSIONS ARE THE PERSONA'S, not this test's object: a format that needs an extension the page could not enable (``EXT_color_buffer_float``, ``EXT_texture_norm16``) is compared with what the capture read
in its context without extensions.

Not here: the pixels the host gives for a count it cannot do (``test_the_coverage_levels_of_a_multisample_edge_follow_the_count_the_host_allocates_e2e.py``); the default framebuffer (``webgl.msaa-samples``).

Run: pytest tests/test_the_sample_counts_of_a_webgl2_renderbuffer_are_the_retails_e2e.py -m e2e -v
"""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import _webgl_sample_counts as sc  # noqa: E402
from _fission_frames import Sites  # noqa: E402
from _waits import wait_until  # noqa: E402

pytestmark = pytest.mark.e2e

SEED = 42

#: The ways a page reads, in the order they are reported: the key of the report and the name the failure message gives.
WAYS = (("top_document", "the top document"), ("top_offscreen", "an OffscreenCanvas of the top document"), ("top_worker", "a Worker of the top document"),
        ("frame_document", "a document of another site"), ("frame_worker", "a Worker of the document of another site"))


def test_the_capture_the_expectation_comes_from_is_the_file_its_sources_name():
    cap, sha, source = sc.capture()
    assert sha == source["sha256"], (
        "tests/data/webgl_sample_counts/summary.json has the sha256 %s and sources.json says %s: the expectation of these tests is read from the capture, so the file must be the one that was made "
        "(copy it again from the study repository, or correct the line of sources.json with the new capture's build)" % (sha, source["sha256"]))
    assert cap["same_readings_in_every_launch"] is True and cap["launches"] >= 2, (
        "the capture's launches did not give the same readings (%r launches): a reading that varies is no expectation" % cap["launches"])
    assert cap["info"]["max_samples"] == source["retail"]["max_samples"] == 8 and cap["info"]["unmasked_renderer"] == source["retail"]["gpu"], (cap["info"], source["retail"])
    assert set(sc.CAPTURE_CONTEXT.values()) <= set(cap["contexts"]), "the capture lacks one of the contexts the tests read: %r" % sorted(cap["contexts"])


def test_the_second_capture_the_unsized_formats_come_from_is_the_file_its_sources_name():
    cap = sc.unsized_capture()
    source, meta = cap["source"], cap["meta"]
    assert cap["sha256"] == source["files_sha256"], (
        "tests/data/webgl_sample_counts/unsized/ is not what sources.json says (sha256 read %r, sources.json %r): the expectation for RGB, RGBA and DEPTH_STENCIL is read from these files, so they "
        "must be the study repository's own (copy them again from captures/firefox-159.0/windows-11-desktop/webgl-sample-counts-unsized/ and correct sources.json)" % (cap["sha256"], source["files_sha256"]))
    assert (meta["firefox"]["Version"], meta["firefox"]["BuildID"], meta["firefox_exe_sha256"], meta["libGLESv2_sha256"]) == (
        source["retail"]["firefox"], source["retail"]["build_id"], source["retail"]["firefox_exe_sha256"], source["retail"]["libGLESv2_sha256"]), (meta, source["retail"])
    assert (meta["page_sha256"], meta["script_sha256"]) == (source["page_sha256"], source["script_sha256"]), "the page and the script of the capture are not the ones sources.json names"
    # the same retail build and the same GPU as the first capture: the two captures are one machine
    _, _, first = sc.capture()
    assert source["retail"] == first["retail"], "the second capture is not the first capture's machine: %r and %r" % (source["retail"], first["retail"])
    assert len(cap["launches"]) == 2 and [l["extensions_enabled"] for l in cap["launches"]] == [{}, {"EXT_color_buffer_float": True}], [l["extensions_enabled"] for l in cap["launches"]]
    for launch in cap["launches"]:
        assert launch["max_samples"] == source["retail"]["max_samples"] == 8 and launch["renderer"] == source["retail"]["gpu"], (launch["max_samples"], launch["renderer"])
        assert all(launch["formats"][name]["thrown"] is None for name in sc.LIST_FORMATS), launch["formats"]
    # the two launches (without and with the extension) read the same lists and errors: a reading that varies is no expectation
    assert cap["launches"][0]["formats"] == cap["launches"][1]["formats"], "the two launches of the second capture differ: %r" % ([l["formats"] for l in cap["launches"]],)
    # summary.md, the table of summarize_unsized.py, says the same as the raw launches
    for name in sc.LIST_FORMATS:
        f = cap["launches"][0]["formats"][name]
        row = "| %s (%s) | Int32Array %s | %s |" % (name, f["enum"], f["list"], f["error"])
        assert row in cap["summary"], "summary.md has no row %r: the table and the raw launches disagree" % row


def test_the_formula_gives_the_list_and_the_error_of_the_second_capture_at_the_max_samples_of_the_capture():
    cap = sc.unsized_capture()
    for launch in cap["launches"]:
        for name in sc.LIST_FORMATS:
            read = launch["formats"][name]
            assert sc.unsized_formula(name, launch["max_samples"]) == (read["list"], read["error"]), (
                "the formula of %s at MAX_SAMPLES %d is %r and the capture read %r" % (name, launch["max_samples"], sc.unsized_formula(name, launch["max_samples"]), (read["list"], read["error"])))
            if name in sc.UNSIZED_FORMATS:  # the text the page of READ_JS writes for the group, as the e2e tests below compare it
                assert sc.unsized_text(read["list"], read["error"]) == sc.expected(None, {"label": "all", "extensions_enabled": {}}, launch["max_samples"], name, "unsized"), name
    # RGB and RGBA follow MAX_SAMPLES like the sized formats; DEPTH_STENCIL does not depend on it
    for name in sc.UNSIZED_FORMATS:
        assert sc.unsized_formula(name, 4) == ([4, 2, 1], "NO_ERROR") and sc.unsized_formula(name, 16) == ([16, 8, 4, 2, 1], "NO_ERROR"), name
    assert {repr(sc.unsized_formula("DEPTH_STENCIL", m)) for m in sc.DECLARED_MAX} == {repr(([], "INVALID_ENUM"))}


def test_the_formula_gives_the_capture_text_at_the_max_samples_of_the_capture():
    cap, _, source = sc.capture()
    seen = set()
    for label, context in cap["contexts"].items():
        assert context["max_samples"] == source["retail"]["max_samples"], (label, context["max_samples"])
        for group in context["groups"]:
            klass = sc.classify(group["behaviour"])
            seen.add(klass)
            assert sc.formula(klass, context["max_samples"]) == group["behaviour"], (
                "the formula of the class %r at MAX_SAMPLES %d does not write the capture's text for %s in %s:\n  formula: %s\n  capture: %s"
                % (klass, context["max_samples"], group["formats"], label, sc.formula(klass, context["max_samples"]), group["behaviour"]))
    # every class of the formula is one the capture holds, so that no branch of it is untried
    assert seen == {"renderable", "integer", "not_a_renderbuffer_format", "unsized_depth_stencil", "not_exposed"}, sorted(seen)
    # the formula is not the capture at 8 only: another MAX_SAMPLES gives another list, and the counts above it are refused
    assert "list=[4, 2, 1] ;" in sc.formula("renderable", 4) and " 5:INVALID_OPERATION|rb=0|INCO|S=0|B=0" in sc.formula("renderable", 4)
    assert "list=[16, 8, 4, 2, 1] ;" in sc.formula("renderable", 16) and " 9:ok|rb=16|COMP|S=16|B=1" in sc.formula("renderable", 16)


@pytest.fixture(scope="module", params=sc.DECLARED_MAX, ids=lambda m: "max_samples_%d" % m)
def run(request, firefox_binary):
    """One launch with ``MAX_SAMPLES`` = the parameter declared: what the top document, its Worker, its OffscreenCanvas and a document of another site (with its Worker) read."""
    from invisible_playwright import InvisiblePlaywright

    maximum = request.param
    prefs = dict(sc.ISOLATION_PREFS)
    prefs.update(sc.declared(SEED, maximum))
    with Sites() as sites:
        sites.route("C", "/frame", sc.page(None, "frame"))
        sites.route("A", "/", sc.page(sites.url("C", "/frame"), "top"))
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, humanize=False, headless=True,
                                 locale="en-US", timezone="America/New_York", extra_prefs=prefs) as browser:
            page = browser.new_context().new_page()
            page.goto(sites.url("A", "/"), wait_until="load", timeout=60_000)
            reported = wait_until(lambda: page.evaluate("() => window.__done"), 180, lambda: page.wait_for_timeout(200))
            reads = page.evaluate("() => window.__reads")
    top, frame = reads.get("top", {}), reads.get("frame", {})
    ways = {"top_document": top.get("document", {}).get("all"), "top_offscreen": top.get("offscreen"), "top_worker": (top.get("worker") or {}).get("reading"),
            "frame_document": frame.get("document", {}).get("all"), "frame_worker": (frame.get("worker") or {}).get("reading")}
    return {"max": maximum, "reported": reported, "reads": reads, "ways": ways, "top_contexts": top.get("document", {})}


def _what_went_wrong(run):
    """The errors of the reports, short: a whole reading is a hundred kilobytes and says nothing of why one is missing."""
    return {name: {"error": report.get("error"), "worker": (report.get("worker") or {}).get("error"),
                   "contexts": {k: v.get("error") for k, v in report.get("document", {}).items()}} for name, report in run["reads"].items()}


def _every_way_reported(run):
    assert run["reported"], "the documents did not both report before the deadline: %r" % _what_went_wrong(run)
    for key, name in WAYS:
        reading = run["ways"][key]
        assert reading and "formats" in reading, "%s gave no reading (an absence is not an agreement): %r; the reports: %r" % (
            name, {k: v for k, v in (reading or {}).items() if k != "formats"}, _what_went_wrong(run))


def _mismatches(cap, reading, maximum):
    """One line per format of ``reading`` whose text is not the expected one for ``maximum``, with both texts."""
    out = []
    for fmt in reading["formats"]:
        want = sc.expected(cap, reading, maximum, fmt["format"], fmt["group"])
        if fmt["text"] != want:
            out.append("%s:\n    read:     %s\n    expected: %s" % (fmt["format"], fmt["text"], want))
    return out


def test_the_declared_max_samples_is_what_every_way_of_reading_it_gives(run):
    """The precondition of every other test of the launch: ``MAX_SAMPLES`` is the declared number in the page, a Worker and the document of another site."""
    _every_way_reported(run)
    read = {key: run["ways"][key]["max_samples"] for key, _ in WAYS}
    assert set(read.values()) == {run["max"]}, "MAX_SAMPLES declared as %d reads %r in these ways: the declaration is not what the page reads, so nothing else of this launch can be judged" % (run["max"], read)


def test_the_top_document_reads_the_retail_lists_and_cells_for_every_format(run):
    """The three contexts of the capture, every format, every requested count, with the format's class taken from the capture and written for the declared ``MAX_SAMPLES``;
    and NUM_SAMPLE_COUNTS, which a page cannot ask for, is INVALID_ENUM for every format as in the capture's raw readings."""
    _every_way_reported(run)
    cap, _, _ = sc.capture()
    bad = []
    for key in ("all", "none", "noaa"):
        reading = run["top_contexts"].get(key)
        assert reading and "formats" in reading, "the top document gave no reading in the context %s: %r" % (key, reading)
        lines = _mismatches(cap, reading, run["max"])
        bad += ["[context %s] %s" % (key, line) for line in lines]
        # NUM_SAMPLE_COUNTS: INVALID_ENUM for every format that was measured at all (the formats not exposed were not asked)
        # (the formats of the second capture, RGB and RGBA, are read for their list only: their NUM_SAMPLE_COUNTS was not captured and is not asked)
        not_asked = {f["format"] for f in reading["formats"] if f["text"].startswith("not exposed") or f["group"] == "unsized"}
        wrong = {f["format"]: (f["num_error"], f.get("num_thrown")) for f in reading["formats"] if f["format"] not in not_asked and f["num_error"] != "INVALID_ENUM"}
        assert not wrong, "NUM_SAMPLE_COUNTS is INVALID_ENUM for every format in the capture; here (error, exception) of these formats is: %r" % wrong
    assert not bad, "MAX_SAMPLES %d declared: %d reading(s) of the top document are not the retail's:\n%s" % (run["max"], len(bad), "\n".join(bad[:6]))


def test_an_offscreencanvas_a_worker_and_a_document_of_another_site_read_the_same_counts_as_the_top_document(run):
    """Each way compared with the expected text of the format, and with the top document's own text: the answers do not depend on where the page reads."""
    _every_way_reported(run)
    cap, _, _ = sc.capture()
    top = {f["format"]: f["text"] for f in run["ways"]["top_document"]["formats"]}
    bad = []
    for key, name in WAYS[1:]:
        reading = run["ways"][key]
        bad += ["[%s] %s" % (name, line) for line in _mismatches(cap, reading, run["max"])]
        apart = [f["format"] for f in reading["formats"] if f["text"] != top.get(f["format"])]
        assert not apart, "%s reads another text than the top document for %d format(s), the first %r: the count a page reads depends on where it reads" % (name, len(apart), apart[:5])
    assert not bad, "MAX_SAMPLES %d declared: %d reading(s) outside the top document are not the retail's:\n%s" % (run["max"], len(bad), "\n".join(bad[:6]))


def test_rgb_rgba_and_depth_stencil_read_the_retail_list_and_the_error_right_after_it_in_every_way(run):
    """The second capture, read raw: the list ``getInternalformatParameter(RENDERBUFFER, f, SAMPLES)`` returns and the ``getError()`` right after it, for RGB and RGBA (the list of the sized colour
    formats, ``NO_ERROR``) and for DEPTH_STENCIL (an empty list and one ``INVALID_ENUM``, the same at every ``MAX_SAMPLES``), in the five ways a page reads and in the top document's three contexts.
    On an engine without the answer the host's GL speaks here (another list, or another error): the line ``got != want`` below is the comparison that turns red."""
    _every_way_reported(run)
    readings = [(name, run["ways"][key]) for key, name in WAYS]
    readings += [("the top document, context %s" % key, run["top_contexts"][key]) for key in ("none", "noaa")]
    bad = []
    for way, reading in readings:
        by_name = {f["format"]: f for f in reading["formats"]}
        for name in sc.LIST_FORMATS:
            fmt = by_name.get(name)
            want = sc.unsized_formula(name, run["max"])
            if fmt is None:
                bad.append("%s: %s was not read" % (way, name))
                continue
            got = (fmt.get("list"), fmt.get("list_error"))
            if got != want or fmt.get("list_thrown"):
                bad.append("%s: %s read list %r and getError %s%s, retail reads %r and %s" % (way, name, got[0], got[1], " (threw %s)" % fmt["list_thrown"] if fmt.get("list_thrown") else "", want[0], want[1]))
    assert not bad, "MAX_SAMPLES %d declared: %d reading(s) of the list and the error after it are not the retail's:\n%s" % (run["max"], len(bad), "\n".join(bad[:8]))

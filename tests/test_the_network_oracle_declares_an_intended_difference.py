"""The network A/B oracle's declared differences (ci/ab-network-expected.json): a difference a release is known to make, as narrow as what it explains.

The gate's run 48257879159 (job 148231282064, ``gate / wrapper.e2e.ab_network-linux-x86_64``) was red on 1150 leaves, all of one kind, on journey step 10 and on every seed: each GET of the
tab that step opens ends, on the published set, with the two headers ``Pragma: no-cache`` and ``Cache-Control: no-cache`` and the candidate's same request does not have them (the context
route no longer disables the cache). The judge had no way to say that a difference is intended: only the A/A's noise was excused. Here the pair of transcripts is built the same way, small and
synthetic, and the judge is held to what the declaration says and nothing more: the extra trailing headers and their names in the header order are explained, on the listed os and steps,
in the A/B only; any other difference in the same request, the pair on a step or an os that is not listed, a malformed file and an entry that explains nothing are red.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ci_ab_network as ab  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
PAIR = [["Pragma", "no-cache"], ["Cache-Control", "no-cache"]]
BASE = [["Host", "journey-a.test:A"], ["User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:159.0) Gecko/20100101 Firefox/159.0"], ["Accept", "*/*"],
        ["Accept-Language", "en-US,en;q=0.9"], ["Accept-Encoding", "gzip, deflate"], ["Referer", "http://journey-a.test:A/"], ["Connection", "keep-alive"], ["Priority", "u=4"]]
SEEDS = ("0", "2")
STEPS = ("09", "10")


def entry(**changes):
    row = {"id": "route-keeps-the-cache", "os": ["linux", "windows"], "steps": ["10"], "published_trailing_headers": copy.deepcopy(PAIR),
           "reason": "a context route no longer disables the cache", "source": "wrapper#649"}
    row.update(changes)
    return row


def request(headers, count=1):
    return {"count": count, "body_length": 0, "headers": copy.deepcopy(headers), "name_orders": [",".join(h[0] for h in headers)]}


def transcript(label, pair_on=(), platform="linux", steps=STEPS, seeds=SEEDS):
    """A transcript with a request of each kind in each step: two GETs and a POST (a POST has no pair on any side, as in the run). ``pair_on`` is the steps whose GETs carry the pair."""
    def step(number):
        tail = PAIR if number in pair_on else []
        return {"name": "step " + number, "ok": True,
                "requests": {"GET A/hold?id=sf<TOK>0": request(BASE + tail), "GET O/r?kind=js&id=ads0": request(BASE + tail), "POST A/beacon?src=load&n=1": request(BASE)}}
    return {"format": ab.FORMAT, "label": label, "platform": platform,
            "seeds": {s: {"journey": {"steps": {n: step(n) for n in steps}}, "lab": {"direct": {"witness_tcp": []}}} for s in seeds}}


def compare(a, b, declared=None):
    """The A/B of the oracle; ``declared`` is given only when there is one, so the same call runs on the oracle as it was before the entries existed."""
    extra = {} if declared is None else {"declared": declared}
    return ab.compare_transcripts(a, b, [], 0, "firefox-72", "candidate", **extra)


def the_run():
    return transcript("firefox-72", pair_on=("10",)), transcript("candidate")


GETS = 2 * len(SEEDS)  # the GETs of step 10 over the seeds
LEAVES = GETS * 5  # per GET: two headers of two leaves each (name, value) and one header order


# -
# The case of the run.

def test_the_pair_of_the_run_is_red_without_the_declaration():
    a, b = the_run()
    report = compare(a, b)
    assert report["verdict"] == "red"
    assert len(report["differences"]) == LEAVES and report["declared"] == []
    assert {d["path"].split("/")[4] for d in report["differences"]} == {"10"}
    assert "seeds/0/journey/steps/10/requests/GET A/hold?id=sf<TOK>0/headers/8/0" in {d["path"] for d in report["differences"]}


def test_the_pair_of_the_run_is_green_with_the_declaration_and_is_reported_by_id():
    a, b = the_run()
    without = compare(a, b)
    report = compare(a, b, [entry()])
    assert report["verdict"] == "green", report["problems"]
    assert report["differences"] == [] and report["stale_declared"] == [] and report["problems"] == []
    assert report["declared"] == [{"id": "route-keeps-the-cache", "requests": GETS, "leaves": LEAVES}]
    assert report["leaves"] == without["leaves"], "the leaves a declaration explains were compared: the floor counts them"


def test_the_report_and_the_diff_file_say_what_was_declared(tmp_path, capsys):
    a, b = the_run()
    pa, pb, declared = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "expected.json"
    ab.write_json(pa, a)
    ab.write_json(pb, b)
    declared.write_text(json.dumps({"format": ab.DECLARED_FORMAT, "declared": [entry()]}), encoding="utf-8")
    volatile = tmp_path / "volatile.json"
    volatile.write_text(json.dumps({"format": ab.VOLATILE_FORMAT, "entries": []}), encoding="utf-8")
    code = ab.main(["compare", str(pa), str(pb), "--volatile", str(volatile), "--declared", str(declared), "--out", str(tmp_path / "diff.json")])
    assert code == 0
    diff = json.loads((tmp_path / "diff.json").read_text(encoding="utf-8"))
    assert diff["verdict"] == "green" and diff["declared"] == [{"id": "route-keeps-the-cache", "requests": GETS, "leaves": LEAVES}] and diff["stale_declared"] == []
    assert "DECLARED route-keeps-the-cache: %d leaves of %d requests" % (LEAVES, GETS) in capsys.readouterr().out


def test_a_declared_pair_is_explained_on_both_systems_and_only_on_those_the_entry_names():
    a, b = transcript("firefox-72", ("10",), platform="win32"), transcript("candidate", platform="win32")
    assert compare(a, b, [entry()])["verdict"] == "green"
    only_linux = [entry(os=["linux"])]
    report = compare(a, b, only_linux)
    assert report["verdict"] == "red" and len(report["differences"]) == LEAVES and report["declared"] == [] and report["stale_declared"] == [], "an entry of another os is not applied and not judged"
    assert compare(*the_run(), only_linux)["verdict"] == "green"


# -
# Narrow: everything else in the same request is red.

def test_another_changed_header_in_a_request_of_step_10_is_red_and_that_request_is_not_declared_at_all():
    a, b = the_run()
    b["seeds"]["0"]["journey"]["steps"]["10"]["requests"]["GET A/hold?id=sf<TOK>0"]["headers"][2][1] = "text/html"
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red"
    paths = [d["path"] for d in report["differences"]]
    assert "seeds/0/journey/steps/10/requests/GET A/hold?id=sf<TOK>0/headers/2/1" in paths, "the changed value is a difference"
    assert any(p.startswith("seeds/0/journey/steps/10/requests/GET A/hold?id=sf<TOK>0/headers/8/") for p in paths), "the pair of that request stays red with it: the request is not as declared"
    assert report["declared"] == [{"id": "route-keeps-the-cache", "requests": GETS - 1, "leaves": LEAVES - 5}], "the other requests are still declared"
    near = [p for p in report["problems"] if p.startswith("seed 0, journey step 10, GET A/hold?id=sf<TOK>0:")]
    assert len(near) == 1 and "'route-keeps-the-cache'" in near[0] and "Pragma: no-cache, Cache-Control: no-cache" in near[0] and "not the candidate's headers followed by" in near[0]


@pytest.mark.parametrize("published_tail,why", [
    ([["Pragma", "no-cache"], ["Cache-Control", "max-age=0"]], "ends with"),
    ([["Cache-Control", "no-cache"], ["Pragma", "no-cache"]], "ends with"),
    ([["Pragma", "no-cache"]], "not the candidate's headers followed by"),
    ([["Pragma", "no-cache"], ["Cache-Control", "no-cache"], ["X-Extra", "1"]], "not the candidate's headers followed by"),
])
def test_a_pair_that_is_not_exactly_the_declared_one_in_that_order_is_red(published_tail, why):
    a, b = the_run()
    for step in a["seeds"]["0"]["journey"]["steps"].values():
        for name, req in step["requests"].items():
            if name.startswith("GET A/hold") and req["headers"] != BASE:
                req.update(request(BASE + published_tail))
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red"
    assert any(why in p for p in report["problems"] if p.startswith("seed 0, journey step 10, GET A/hold")), report["problems"][:3]
    assert any(d["path"].startswith("seeds/0/journey/steps/10/requests/GET A/hold?id=sf<TOK>0/headers/") for d in report["differences"])


def test_the_published_order_must_be_the_candidates_plus_the_names():
    a, b = the_run()
    a["seeds"]["2"]["journey"]["steps"]["10"]["requests"]["GET O/r?kind=js&id=ads0"]["name_orders"] = ["Host,Pragma,Cache-Control,User-Agent"]
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red"
    assert [d["path"] for d in report["differences"] if "GET O/r?kind=js&id=ads0" in d["path"] and d["path"].startswith("seeds/2/")] != []
    assert any("header order" in p for p in report["problems"])


def test_the_count_and_the_body_length_of_a_declared_request_are_still_compared():
    a, b = the_run()
    b["seeds"]["0"]["journey"]["steps"]["10"]["requests"]["GET A/hold?id=sf<TOK>0"]["count"] = 2
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red"
    assert [d["path"] for d in report["differences"]] == ["seeds/0/journey/steps/10/requests/GET A/hold?id=sf<TOK>0/count"]
    assert report["declared"][0]["requests"] == GETS


def test_a_request_the_candidate_does_not_make_is_not_explained():
    a, b = the_run()
    del b["seeds"]["0"]["journey"]["steps"]["10"]["requests"]["GET A/hold?id=sf<TOK>0"]
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red"
    assert any(d["path"].startswith("seeds/0/journey/steps/10/requests/GET A/hold?id=sf<TOK>0/") for d in report["differences"])
    assert report["declared"][0]["requests"] == GETS - 1


# -
# Narrow: the step and the os.

def test_the_same_pair_on_a_step_the_entry_does_not_name_is_red():
    a, b = transcript("firefox-72", pair_on=("09", "10")), transcript("candidate")
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red"
    assert {d["path"].split("/")[4] for d in report["differences"]} == {"09"} and len(report["differences"]) == LEAVES
    assert report["declared"] == [{"id": "route-keeps-the-cache", "requests": GETS, "leaves": LEAVES}]


def test_the_pair_on_step_9_alone_is_red_and_the_entry_for_step_10_is_stale():
    a, b = transcript("firefox-72", pair_on=("09",)), transcript("candidate")
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red" and len(report["differences"]) == LEAVES
    assert report["stale_declared"] == ["route-keeps-the-cache"] and any("stale" in p for p in report["problems"])


def test_an_entry_names_each_of_its_steps():
    a, b = transcript("firefox-72", pair_on=("09", "10")), transcript("candidate")
    report = compare(a, b, [entry(steps=["09", "10"])])
    assert report["verdict"] == "green" and report["declared"] == [{"id": "route-keeps-the-cache", "requests": 2 * GETS, "leaves": 2 * LEAVES}]


# -
# Stale.

def test_an_entry_that_explains_nothing_in_a_run_it_applies_to_is_red_and_says_remove_it():
    a, b = transcript("firefox-72"), transcript("candidate")  # the published set carries the change: the two sides agree
    report = compare(a, b, [entry()])
    assert report["verdict"] == "red" and report["differences"] == [] and report["declared"] == [] and report["stale_declared"] == ["route-keeps-the-cache"]
    (problem,) = report["problems"]
    assert "'route-keeps-the-cache'" in problem and "stale, remove it from ci/ab-network-expected.json" in problem and "10" in problem
    assert compare(a, b)["verdict"] == "green", "without the entry the same run is green"


def test_an_entry_is_not_judged_in_a_run_that_did_not_walk_its_step_or_its_os():
    short = transcript("firefox-72", steps=("09",)), transcript("candidate", steps=("09",))
    assert compare(*short, [entry()])["verdict"] == "green" and compare(*short, [entry()])["stale_declared"] == []
    other = transcript("firefox-72", platform="win32"), transcript("candidate", platform="win32")
    report = compare(*other, [entry(os=["linux"])])
    assert report["verdict"] == "green" and report["stale_declared"] == []
    unknown = transcript("firefox-72", platform="darwin"), transcript("candidate", platform="darwin")
    assert compare(*unknown, [entry()])["verdict"] == "green"


# -
# The A/A.

def test_the_a_a_never_applies_a_declaration(tmp_path):
    a, b = the_run()
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    ab.write_json(pa, a)
    ab.write_json(pb, b)
    declared = tmp_path / "expected.json"
    declared.write_text(json.dumps({"format": ab.DECLARED_FORMAT, "declared": [entry()]}), encoding="utf-8")
    report = ab.compare_files(pa, pb, None, 0, _empty_volatile(tmp_path), control=True, declared_path=declared)
    assert report["verdict"] == "red" and len(report["differences"]) == LEAVES and report["declared"] == [] and report["stale_declared"] == []
    # an entry that would be stale in an A/B is nothing in the A/A: the engine against itself is equal and green
    same = tmp_path / "same.json"
    ab.write_json(same, transcript("firefox-72-again"))
    pc = tmp_path / "c.json"
    ab.write_json(pc, transcript("firefox-72"))
    quiet = ab.compare_files(pc, same, None, 0, _empty_volatile(tmp_path), control=True, declared_path=declared)
    assert quiet["verdict"] == "green" and quiet["stale_declared"] == [] and quiet["declared"] == []
    assert ab.main(["compare", str(pa), str(pb), "--volatile", str(_empty_volatile(tmp_path)), "--declared", str(declared), "--a-a"]) == 2


def _empty_volatile(tmp_path):
    path = tmp_path / "volatile.json"
    path.write_text(json.dumps({"format": ab.VOLATILE_FORMAT, "entries": []}), encoding="utf-8")
    return path


def test_the_a_b_of_the_files_applies_the_declaration_and_the_exit_code_follows(tmp_path):
    a, b = the_run()
    pa, pb = tmp_path / "a.json", tmp_path / "b.json"
    ab.write_json(pa, a)
    ab.write_json(pb, b)
    declared = tmp_path / "expected.json"
    declared.write_text(json.dumps({"format": ab.DECLARED_FORMAT, "declared": [entry()]}), encoding="utf-8")
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"format": ab.DECLARED_FORMAT, "declared": []}), encoding="utf-8")
    base = ["compare", str(pa), str(pb), "--volatile", str(_empty_volatile(tmp_path))]
    assert ab.main(base + ["--declared", str(declared)]) == 0
    assert ab.main(base + ["--declared", str(empty)]) == 1
    same = tmp_path / "same.json"
    ab.write_json(same, transcript("firefox-72"))
    assert ab.main(["compare", str(same), str(pb), "--volatile", str(_empty_volatile(tmp_path)), "--declared", str(declared)]) == 1, "an entry the run does not show is red"


# -
# The file.

#: ci/ab-network-expected.json as it was while the published engine was firefox-74 (byte for byte).
PORT_IDS = ["user-agent-of-each-engine", "fetch-priority-default-162", "fetch-priority-high-162", "fetch-priority-low-162", "ice-servers-opened-by-the-parent-162"]

AAAA_SHIPPED = ROOT / "tests" / "data" / "ab_network_expected_firefox_77.json"


def test_the_shipped_file_loads_with_its_format_and_declares_only_the_aaaa_of_the_candidate_against_firefox_74():
    assert [e["id"] for e in ab.load_declared()] == PORT_IDS, "the live file declares only what Firefox 162 changes from the published 159: one more, one less or another id is red"
    declared = ab.load_declared(AAAA_SHIPPED)
    assert [e["id"] for e in declared] == ["the-candidate-asks-the-aaaa-as-retail"], "one entry, the AAAA of the candidate: one more, one less or another id is red"
    (entry,) = declared
    assert entry["os"] == ["linux", "windows"] and entry["published"] == "firefox-74" and entry["candidate_added_type"] == 28
    assert entry["stock_test"] == "tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared"
    assert sorted(entry) == sorted(ab.DECLARED_ADDED_KEYS), "the entry is of the AAAA kind and has no other key"
    assert json.loads((ROOT / "ci" / "ab-network-expected.json").read_text(encoding="utf-8"))["format"] == "ab-network-expected/1"


def test_with_the_shipped_file_the_pair_of_the_run_is_red_and_the_journey_still_routes_its_context():
    a, b = the_run()
    assert compare(a, b, ab.load_declared(AAAA_SHIPPED))["verdict"] == "red", "the shipped declaration does not hide the pair: if the published set sent it again, the A/B would say so"
    # the cause of the pair is in the journey: a context route installed before the first page, and a step that opens a tab of that context
    driver = (ROOT / "tests" / "fakeweb" / "profile_p4.py").read_text(encoding="utf-8")
    drive = driver[driver.index("def drive("):]
    assert drive.index("install_route(context)") < drive.index("context.new_page()")
    assert "self.ctx.expect_page()" in driver[driver.index("def s10_blank_tab"):driver.index("def s11_download")]


@pytest.mark.parametrize("document,word", [
    ({"format": "ab-network-expected/2", "declared": []}, "ab-network-expected/1"),
    ({"format": ab.DECLARED_FORMAT}, "exactly format and declared"),
    ({"format": ab.DECLARED_FORMAT, "declared": [], "about": "x"}, "exactly format and declared"),
    ({"format": ab.DECLARED_FORMAT, "declared": [{k: v for k, v in entry().items() if k != "source"}]}, "exactly"),
    ({"format": ab.DECLARED_FORMAT, "declared": [dict(entry(), who="me")]}, "exactly"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(reason=" ")]}, "no reason"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(source="")]}, "no source"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(id="")]}, "no id"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(), entry()]}, "twice"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(os=["macos"])]}, "os"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(os=[])]}, "os"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(os="linux")]}, "os"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(steps=[])]}, "steps"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(steps=["10", "10"])]}, "steps"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(steps=["ten"])]}, "steps"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(steps=[10])]}, "steps"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(published_trailing_headers=[])]}, "published_trailing_headers"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(published_trailing_headers=[["Pragma"]])]}, "published_trailing_headers"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(published_trailing_headers=[["", "x"]])]}, "published_trailing_headers"),
    ({"format": ab.DECLARED_FORMAT, "declared": [entry(published_trailing_headers="Pragma: no-cache")]}, "published_trailing_headers"),
    ({"format": ab.DECLARED_FORMAT, "declared": ["route"]}, "exactly"),
])
def test_a_malformed_file_is_refused_with_the_entry_and_what_to_fix(tmp_path, document, word):
    path = tmp_path / "expected.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(SystemExit) as refused:
        ab.load_declared(path)
    assert word in str(refused.value) and str(path) in str(refused.value)


def test_a_malformed_file_stops_the_a_b_before_the_runs(tmp_path, monkeypatch):
    path = tmp_path / "expected.json"
    path.write_text(json.dumps({"format": "other"}), encoding="utf-8")
    ran = []
    monkeypatch.setattr(ab, "published_engine", lambda *args: ran.append("published") or ("firefox", None, None))
    with pytest.raises(SystemExit):
        ab.main(["ab", "--out", str(tmp_path / "out"), "--candidate", "firefox", "--candidate-seal", "seal.json", "--declared", str(path)])
    assert ran == []

# -
# The port from Firefox 159 to 162: the version in the User-Agent, the Priority of the fetch()es and the process that opens the ICE servers (ci/ab-network-expected.json). Each entry
# explains only that, for the named requests and servers, and only between a published set of 159 and a candidate of 162.

UA_159 = BASE[1][1]
UA_162 = UA_159.replace("rv:159.0", "rv:162.0").replace("Firefox/159.0", "Firefox/162.0")
STUN, TURN, H3 = "198.51.100.5:19302", "198.51.100.7:3478", "10.1.0.110:h3"


def head(version, priority, *rest, dest=None):
    """The headers of one request as that Firefox writes them: the Priority (none when None) before the trailing headers."""
    out = [["Host", "journey-a.test:A"], ["User-Agent", UA_159 if version == 159 else UA_162], ["Accept", "*/*"]]
    if dest is not None:
        out.append(["sec-fetch-dest", dest])
    if priority is not None:
        out.append(["Priority", priority])
    return out + [list(h) for h in rest]


def h1(line, headers):
    return {"request_line": line + " HTTP/1.1", "headers": headers, "body_length": 0, "count": 1}


def h2(method, path, headers):
    return {"pseudo": {":method": method, ":path": path, ":scheme": "https"}, "headers": [[n.lower(), v] for n, v in headers], "end_stream": True,
            "priority": {"depends_on": 0, "exclusive": False, "weight": 22}, "count": 1}


#: (request of the journey, Priority of 159, Priority of 162)
JOURNEY = [("GET A/hold?id=sf<TOK>0", "u=4", None), ("GET O/r?kind=json&id=ads0", "u=4", None), ("POST A/beacon?src=load&n=3", "u=4", None),
           ("POST A/beacon?src=load&n=1", "u=6", "u=6"), ("GET A/r?kind=css&id=sheet", "u=2", "u=2"), ("GET A/api/more?from=5", "u=0", "u=0")]
#: (method, path, sec-fetch-dest, Priority of 159, Priority of 162)
WIRE = [("GET", "/api?x=1", "empty", "u=4", None), ("POST", "/api", "empty", "u=4", None), ("GET", "/api?high=1", "empty", None, "u=2"),
        ("GET", "/api?low=1", "empty", "u=5", "u=4"), ("GET", "/", "document", "u=0, i", "u=0, i")]


def port_transcript(version, label, seeds=SEEDS, platform="linux"):
    new = version == 162
    tail = [["Pragma", "no-cache"], ["Cache-Control", "no-cache"]]
    opener = "browser:parent" if new else "browser:socket"

    def seed():
        journey = {"name": "step 09", "ok": True, "requests": {name: request(head(version, after if new else before)) for name, before, after in JOURNEY}}
        one = [h1("%s %s" % (m, p), head(version, after if new else before, *tail, dest=dest)) for m, p, dest, before, after in WIRE]
        two = [h2(m, p, head(version, after if new else before, *tail, dest=dest)) for m, p, dest, before, after in WIRE]
        return {"journey": {"steps": {"09": journey}}, "lab": {"direct": {"witness_tcp": []}},
                "https": {"h1": {"wire": {"requests": sorted(one, key=lambda r: json.dumps(r, sort_keys=True))}},
                          "h2": {"wire": {"requests": sorted(two, key=lambda r: json.dumps(r, sort_keys=True))}}},
                "webrtc": {"candidate_types": ["host", "relay"], "udp": {"openers": {STUN: [opener], TURN: [opener], H3: ["browser:parent"]}}}}

    return {"format": ab.FORMAT, "label": label, "platform": platform, "identity": {"version": "%d.0.2" % version if new else "159.0", "seal": "f" * 40 if new else None},
            "seeds": {s: seed() for s in seeds}}


def port_run(platform="linux"):
    return port_transcript(159, "firefox-79", platform=platform), port_transcript(162, "candidate", platform=platform)


def port_judge(a, b, declared=None):
    return ab.compare_transcripts(a, b, [], 0, a["label"], "candidate", declared=ab.load_declared() if declared is None else declared)


def journey(t, name, seed="0"):
    return t["seeds"][seed]["journey"]["steps"]["09"]["requests"][name]


def wire(t, path, road="h1", seed="0"):
    rows = t["seeds"][seed]["https"][road]["wire"]["requests"]
    (row,) = [r for r in rows if ab._asked(r).split(" ")[1] == path]
    return row


def set_priority(record, value):
    record["headers"] = ab._with_priority(record["headers"], value)
    if "name_orders" in record:
        record["name_orders"] = [",".join(h[0] for h in record["headers"])]


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_the_three_differences_of_162_are_explained_leaf_by_leaf_on_both_systems(platform):
    a, b = port_run(platform)
    without = port_judge(a, b, declared=[])
    assert without["verdict"] == "red" and without["differences"]
    report = port_judge(a, b)
    assert report["verdict"] == "green", report["problems"]
    assert report["differences"] == [] and report["stale_declared"] == [] and report["problems"] == []
    assert [e["id"] for e in report["declared"]] == PORT_IDS
    assert sum(e["leaves"] for e in report["declared"]) == len(without["differences"]), "every leaf is explained by one entry, none twice"
    assert {e["id"]: e.get("servers") for e in report["declared"]}["ice-servers-opened-by-the-parent-162"] == 2 * len(SEEDS)


@pytest.mark.parametrize("name, value", [("GET A/hold?id=sf<TOK>0", "u=4"), ("GET A/hold?id=sf<TOK>0", "u=3"), ("POST A/beacon?src=load&n=3", "u=4")])
def test_a_fetch_of_the_journey_that_162_writes_otherwise_is_red(name, value):
    a, b = port_run()
    set_priority(journey(b, name), value)
    report = port_judge(a, b)
    assert report["verdict"] == "red"
    assert any("fetch-priority-default-162" in p and name in p for p in report["problems"]), report["problems"]


@pytest.mark.parametrize("name", ["GET A/r?kind=css&id=sheet", "POST A/beacon?src=load&n=1", "GET A/api/more?from=5"])
def test_a_request_the_entries_do_not_name_that_loses_its_priority_is_red(name):
    a, b = port_run()
    set_priority(journey(b, name), None)
    report = port_judge(a, b)
    assert report["verdict"] == "red"
    left = [d["path"] for d in report["differences"]]
    assert left and all(name in p and p.startswith("seeds/0/journey/") for p in left), left


@pytest.mark.parametrize("road", ["h1", "h2"])
@pytest.mark.parametrize("path, value", [("/api?x=1", "u=4"), ("/api?high=1", "u=3"), ("/api?high=1", None), ("/api?low=1", "u=5"), ("/", None)])
def test_a_request_of_the_https_wire_that_162_writes_otherwise_is_red(road, path, value):
    a, b = port_run()
    set_priority(wire(b, path, road), value)
    report = port_judge(a, b)
    assert report["verdict"] == "red"
    assert any(d["path"].startswith("seeds/0/https/%s/wire/requests/" % road) for d in report["differences"]), report["differences"]


def test_a_fetch_that_has_a_destination_is_not_one_of_the_fetches():
    a, b = port_run()
    for t, value in ((a, "u=4"), (b, None)):
        row = wire(t, "/api?x=1")
        row["headers"] = [[n, "image" if n == "sec-fetch-dest" else v] for n, v in row["headers"]]
        set_priority(row, value)
    report = port_judge(a, b)
    assert report["verdict"] == "red" and any(d["path"].startswith("seeds/0/https/h1/wire/requests/") for d in report["differences"])


def test_another_change_in_the_user_agent_is_red():
    a, b = port_run()
    record = journey(b, "GET A/r?kind=css&id=sheet")
    record["headers"][1][1] = record["headers"][1][1].replace("Win64; x64", "WOW64")
    report = port_judge(a, b)
    assert report["verdict"] == "red" and any("WOW64" in str(d) for d in report["differences"])


def test_a_user_agent_that_keeps_the_old_version_is_red():
    a, b = port_run()
    journey(b, "GET A/r?kind=css&id=sheet")["headers"][1][1] = UA_159
    report = port_judge(a, b)
    assert report["verdict"] == "red" and any("user-agent-of-each-engine" in p for p in report["problems"]), report["problems"]


@pytest.mark.parametrize("target, opener", [(H3, "browser:socket"), (STUN, "browser:socket"), (TURN, "browser:content")])
def test_an_opener_that_does_not_move_as_declared_is_red(target, opener):
    a, b = port_run()
    b["seeds"]["0"]["webrtc"]["udp"]["openers"][target] = [opener]
    assert port_judge(a, b)["verdict"] == "red"


def test_another_server_that_moves_to_the_parent_is_red():
    a, b = port_run()
    a["seeds"]["0"]["webrtc"]["udp"]["openers"]["10.0.0.9:53"] = ["browser:socket"]
    b["seeds"]["0"]["webrtc"]["udp"]["openers"]["10.0.0.9:53"] = ["browser:parent"]
    report = port_judge(a, b)
    assert report["verdict"] == "red"
    assert [d["path"] for d in report["differences"]] == ["seeds/0/webrtc/udp/openers/10.0.0.9:53/0"] or [d["path"] for d in report["differences"]] == ["seeds/0/webrtc/udp/openers/10.0.0.9:53"]


def test_once_the_published_set_is_the_80_the_entries_are_red_until_they_are_removed():
    a, b = port_transcript(162, "firefox-80"), port_transcript(162, "candidate")
    report = port_judge(a, b)
    assert report["verdict"] == "red" and report["declared"] == []
    for one in PORT_IDS[1:]:
        assert any(one in p and "Remove it" in p for p in report["problems"]), (one, report["problems"])
    assert report["stale_declared"] == [PORT_IDS[0]] and any(PORT_IDS[0] in p and "it is stale" in p for p in report["problems"]), "two builds of one major version write one User-Agent: %s" % report["problems"]
    assert compare(a, b, [])["verdict"] == "green", "the pair itself has no difference"


def test_an_entry_that_finds_nothing_to_explain_is_stale():
    a, b = port_transcript(162, "firefox-79"), port_transcript(162, "candidate")
    report = port_judge(a, b)
    assert report["verdict"] == "red"
    assert report["stale_declared"] == PORT_IDS


@pytest.mark.parametrize("change", [
    {"id": "user-agent-of-each-engine", "user_agent_engine_version": False}, {"id": "fetch-priority-default-162", "candidate_priority": "u=4"},
    {"id": "fetch-priority-default-162", "requests": []}, {"id": "fetch-priority-default-162", "requests": ["GET /("]},
    {"id": "fetch-priority-default-162", "published": " "}, {"id": "fetch-priority-default-162", "published_priority": 4},
    {"id": "ice-servers-opened-by-the-parent-162", "candidate_ice_opener": "browser:socket"}, {"id": "ice-servers-opened-by-the-parent-162", "candidate_ice_opener": "parent"},
])
def test_a_malformed_entry_of_the_port_is_refused(tmp_path, change):
    rows = [dict(e, **{k: v for k, v in change.items() if k != "id"}) for e in ab.load_declared() if e["id"] == change["id"]]
    path = tmp_path / "expected.json"
    path.write_text(json.dumps({"format": ab.DECLARED_FORMAT, "declared": rows}), encoding="utf-8")
    with pytest.raises(SystemExit) as refused:
        ab.load_declared(path)
    assert change["id"] in str(refused.value)


def test_the_requests_of_the_shipped_entries_are_the_fetches_the_journey_and_the_https_walk_send():
    asked = [p for e in ab.load_declared() if "requests" in e for p in e["requests"]]
    for one in ("GET /api?x=1", "POST /api", "GET /api?high=1", "GET /api?low=1"):
        assert sum(1 for p in asked if ab.re.fullmatch(p, one)) == 1, one
    for text in ("fetch('/api?x=1'", "fetch('/api', {method: 'POST'", "fetch('/api?high=1', {cache: 'no-store', priority: 'high'})", "fetch('/api?low=1', {cache: 'no-store', priority: 'low'})"):
        assert text in ab.FETCH_JS, text

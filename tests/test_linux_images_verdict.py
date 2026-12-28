"""The verdict of the Linux images suite (ci/linux-images): the outcome of a cell is what the official Firefox does in the same container."""
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("linux_images_lab", Path(__file__).parents[1] / "ci" / "linux-images" / "lab.py")
lab = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lab)
_PROBE_SPEC = importlib.util.spec_from_file_location("linux_images_probe", Path(__file__).parents[1] / "ci" / "linux-images" / "probe.py")
probe = importlib.util.module_from_spec(_PROBE_SPEC)
_PROBE_SPEC.loader.exec_module(probe)

ADVICE = "RuntimeError: missing libraries: libgtk-3.so.0\n  Install what the browser needs: sudo apt-get install -y libgtk-3-0"


LOOKED_UP = "172.17.0.2:+7"  # the lock of a Firefox that resolves its host name, in a container


def cell(ours=True, ref=True, error="", processes=(), files=(), done=True, pip=0, name="debian-12.deps", home="ok", rootfs="rw", state=None,
         ref_lock=LOOKED_UP, avc1=False, libavcodec=False, major=78, plays=True):
    facts = [{"env": True, "pip": {"rc": pip}, "fetch": {"rc": 0}}]
    for browser, ok in (("ref-headless", ref), ("ours", ours)):
        lock = {"lock": ref_lock} if browser.startswith("ref-") and ok else {}
        facts += [dict({"browser": browser, "launch": n, "ok": ok, "error": "" if ok else error}, **lock) for n in (1, 2)]
    if ours and avc1 is not None:
        facts.append({"browser": "ours", "avc1_encoder": avc1, "libavcodec": libavcodec})
    if ours and plays is not None:
        facts.append({"browser": "ours", "engine_major": major, "h264_aac_plays": plays})
    facts.append({"browser": "ours", "leftovers": True, "processes": list(processes), "files": list(files), "state": state})
    return {"cell": name, "exit": 0, "spec": {"conditions": {"home": home, "rootfs": rootfs}}, "facts": facts + ([{"done": True}] if done else [])}


BARE = "debian-12.bare"  # no libraries: the official Firefox does not open
CLOSED = "cond.pair-02"  # a condition the official Firefox does not open in
NO_HOME = "Could not determine HOME directory"
OURS = "Error: the browser exited during startup.\n  it printed:\n    " + NO_HOME


def by_hand(result, headless, xvfb):
    """The same cell, with what the official Firefox printed when started by hand."""
    fact = next(f for f in result["facts"] if f.get("browser") == "ours" and "launch" in f)
    fact["by_hand"] = {"ref-headless": headless, "ref-xvfb": xvfb}
    return result


def without_home(said, error=OURS, home="unset", ref_hand=None):
    hand = ref_hand or "exit 1; windows []\n[495] a warning\n" + said
    return by_hand(cell(ours=False, ref=False, error=error, name=CLOSED, home=home), hand, hand)


WRITTEN = ["fonts/", "fonts/bundle-fonts-13d4d24f2314a509.list", "geoip/", "geoip/.download.lock", "geoip/.last-check.json",
           "geoip/2026.12.16/", "geoip/2026.12.16/geoip-aio-all.mmdb"]


def state(**changed):
    """The product's fallback state directory as the probe reports it."""
    return dict({"dir": "/tmp/invisible-playwright-state-12345", "directory": True, "mode": 0o700, "owner": 12345, "uid": 12345,
                 "entries": WRITTEN}, **changed)


@pytest.mark.parametrize("result", [
    cell(),
    cell(rootfs="ro", state=state()),                          # the cache is read-only: the state goes to the temporary directory
    cell(home="unwritable", state=state()),
    cell(home="unset", state=state()),
    cell(avc1=True, libavcodec=True),
    cell(ref=False, name=BARE),
    cell(major=77, plays=False),                               # an engine without its own decoders
    cell(ours=False, ref=False, error=ADVICE, name=BARE),
    cell(ours=False, ref=False, error=ADVICE, name=CLOSED),
    cell(ours=False, ref=False, error="Install what the browser needs: apt-get install xvfb (Xvfb was not found)", name=BARE),
    cell(ours=False, ref=False, error="the browser cannot run on this system: it uses musl", name=BARE),
    without_home(NO_HOME),                                     # no HOME: ours reports the line the official one printed
])
def test_a_green_cell(result):
    assert lab.judge(result) == []


@pytest.mark.parametrize("result", [
    cell(ours=False, error=ADVICE),                            # the official one works: an advice is not enough
    cell(ours=False, ref=False, error="TargetClosedError", name=BARE),    # neither works and ours does not say why
    cell(ours=False, ref=False, error="Install what the browser needs: ", name=BARE),  # nothing named
    cell(ref=False),                                           # the official one stops opening where it is expected to
    cell(name=BARE),                                           # and starts to where it is declared not to
    cell(name=CLOSED),
    cell(processes=["firefox"]),
    cell(files=["/tmp/x"]),
    cell(done=False),
    cell(pip=1),
    cell(state=state()),                                       # the cache can be written: that directory is a residue
    cell(home="docker", state=state()),
    cell(rootfs="ro", state=state(mode=0o755)),
    cell(rootfs="ro", state=state(owner=0)),
    cell(rootfs="ro", state=state(directory=False, entries=[])),
    cell(rootfs="ro", state=state(entries=WRITTEN + ["geoip/token"])),
    cell(rootfs="ro", state=state(entries=WRITTEN + ["fonts/bundle-fonts-13d4d24f2314a509.list.7.tmp"])),
    cell(rootfs="ro", state=state(), files=["/tmp/x"]),
    without_home("Another reason"),                            # the official one gave a different line
    without_home(NO_HOME, error="TargetClosedError"),          # ours does not report it
    without_home(NO_HOME, home="ok"),                          # a HOME is set
    without_home(NO_HOME, ref_hand="still running; windows []\n" + NO_HOME),
    without_home(NO_HOME, ref_hand="not run: no binary"),
    cell(ref_lock="127.0.0.1:+7"),                             # the control shows no lookup: our loopback lock would prove nothing
    cell(ref_lock=None),                                       # no lock found for the control
    cell(avc1=True),                                           # the declared H.264 difference is gone where it is declared
    cell(libavcodec=True),                                     # and shows where it is not
    cell(avc1=None),                                           # no reading at all
    cell(plays=False),                                         # H.264 does not play on an engine that brings its decoders
    cell(plays=None),                                          # no reading at all
])
def test_a_red_cell(result):
    assert lab.judge(result)


@pytest.mark.parametrize("target, found", [("127.0.0.1:+41", False), ("127.0.0.1:41", False), (LOOKED_UP, True), (None, True)])
def test_our_profile_lock_stays_on_the_loopback_address(target, found):
    assert bool(probe.lock_findings(target)) is found


@pytest.mark.parametrize("name", ["pr", "all"])
def test_the_list_of_cells_is_at_its_floor(name):
    assert len(lab.chosen(name)) >= lab.FLOORS[name]


def test_a_cell_without_a_result_is_red(tmp_path, capsys):
    assert lab.verdict("pr", str(tmp_path)) == 1
    assert "RED cond.pair-01: no result" in capsys.readouterr().out


def test_the_parts_are_disjoint_and_hold_every_cell():
    parts = [lab.part("%d/6" % i) for i in range(1, 7)]
    assert sorted(sum(parts, [])) == lab.chosen("all")
    assert [len(p) for p in parts] == [10, 9, 9, 9, 9, 9]


def test_a_part_outside_the_count_is_refused():
    for spec in ("0/6", "7/6", "1", "a/6"):
        with pytest.raises(ValueError, match="part"):
            lab.part(spec)


def test_each_row_of_the_candidate_names_the_cells_of_its_part():
    rows = {r["id"]: r for r in json.loads((Path(__file__).parents[1] / "ci" / "required-suites.json").read_text(encoding="utf-8"))}
    test = "tests/test_the_engine_starts_on_linux_distributions_e2e.py::test_the_engine_starts_in_part_%d"
    for i in range(1, 7):
        assert rows["wrapper.e2e.distributions.linux.%d" % i]["tests"] == [test % i]


def test_every_declared_cell_exists():
    assert lab.REF_DOES_NOT_OPEN <= set(lab.chosen("all"))


def test_a_diagnosis_leaves_no_file_of_its_own(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("linux_images_probe", Path(__file__).parents[1] / "ci" / "linux-images" / "probe.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    monkeypatch.setattr(probe, "files", lambda: {str(p) for p in tmp_path.rglob("*")})
    (tmp_path / "of_the_product").mkdir()

    def diagnose():
        (tmp_path / "profile").mkdir()
        (tmp_path / "profile" / "prefs.js").write_text("x")
        return "told"

    assert probe.without_traces(diagnose) == "told"
    assert [p.name for p in tmp_path.iterdir()] == ["of_the_product"]


def test_only_the_exact_state_directory_is_taken_apart(tmp_path):
    spec = importlib.util.spec_from_file_location("linux_images_probe", Path(__file__).parents[1] / "ci" / "linux-images" / "probe.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    own = tmp_path / "invisible-playwright-state-12345"
    (own / "geoip").mkdir(parents=True)
    (own / "geoip" / ".download.lock").write_text("")
    near = tmp_path / "invisible-playwright-state-123450"
    near.mkdir()
    new = {str(p) for p in tmp_path.rglob("*")}
    others, state = probe.own_state(new, str(tmp_path), 12345)
    assert others == {str(near)}
    assert (state["dir"], state["directory"], state["uid"]) == (str(own), True, 12345)
    assert state["entries"] == ["geoip/", "geoip/.download.lock"]
    assert probe.own_state({str(near)}, str(tmp_path), 12345) == ({str(near)}, None)


def test_naming_the_tracking_volume_makes_no_directory_of_the_product(monkeypatch, tmp_path):
    """The volume of the lab is named without asking the product for its directory: asking made the default one, empty, and every cell that was
    given only a key counted it as left behind."""
    import os

    import platformdirs

    from invisible_core import environment, tracking

    asked = []
    monkeypatch.setattr(tracking, "directory", lambda env: asked.append(env) or str(tmp_path / "made"))
    monkeypatch.setattr(platformdirs, "user_data_dir", lambda *_a, **_k: str(tmp_path / "data"))
    monkeypatch.delenv(environment.TRACKING_DIR, raising=False)
    monkeypatch.setenv("PROBE_TRACKING", str(tmp_path / "volume"))
    probe.name_the_tracking_volume()
    assert os.environ[environment.TRACKING_DIR] == str(tmp_path / "volume")
    assert not asked and not (tmp_path / "data").exists(), "the probe made a directory of the product"


def test_naming_the_tracking_volume_works_with_no_home_to_name(monkeypatch, tmp_path):
    """A cell with no HOME and no line in the password file has no user data directory to name: the volume is still named, and the cell runs the product
    to its end instead of stopping in the probe before the browser."""
    import os

    import platformdirs

    from invisible_core import environment

    def no_home(*_args, **_kwargs):
        raise RuntimeError("could not determine the home directory")

    monkeypatch.setattr(platformdirs, "user_data_dir", no_home)
    monkeypatch.setenv(environment.TRACKING_DIR, "before")
    monkeypatch.delenv(environment.TRACKING_DIR)
    monkeypatch.setenv("PROBE_TRACKING", str(tmp_path / "volume"))
    stopped = None
    try:
        probe.name_the_tracking_volume()
    except RuntimeError as error:
        stopped = error
    assert stopped is None, "the probe stops before the browser on a cell with no home to name: %s" % stopped
    assert os.environ[environment.TRACKING_DIR] == str(tmp_path / "volume")


def in_chinese(files):
    """A cell of ours whose language is zh-CN, as the runner's exit address can draw it, with HOME=/tmp/home."""
    result = cell(files=files)
    result["facts"][0]["home"] = "/tmp/home"
    result["facts"].insert(1, {"browser": "ours", "language": "zh-CN", "downloads_folder": "\u4e0b\u8f7d"})
    return result


def test_the_download_folder_of_the_session_language_is_retail_behaviour():
    """The official zh-CN Firefox makes HOME/\u4e0b\u8f7d at startup; the reference here is en-US and makes HOME/Downloads."""
    assert lab.judge(in_chinese(["/tmp/home/\u4e0b\u8f7d"])) == []


@pytest.mark.parametrize("files", [["/tmp/home/\u4e0b\u8f7d", "/tmp/home/\u4e0b\u8f7d/probe.bin"], ["/tmp/\u4e0b\u8f7d"],
                                   ["/tmp/home/other"]])
def test_only_that_folder_is_excused(files):
    assert any(reason.startswith("left behind") for reason in lab.judge(in_chinese(files)))


def test_the_probe_reads_the_download_folder_name_from_the_strings_of_the_language(tmp_path):
    strings = {"en-US": "Downloads", "zh-CN": "\u4e0b\u8f7d", "it": "Scaricati"}
    path = tmp_path / "omni.ja"
    with zipfile.ZipFile(path, "w") as jar:
        for ab, name in strings.items():
            entry = "chrome/%s/locale/%s/mozapps/downloads/downloads.properties" % (ab, ab)
            # the official zh-CN language pack writes spaces around the "=", the en-US strings do not
            line = "downloadsFolder = %s" if ab == "zh-CN" else "downloadsFolder=%s"
            jar.writestr(entry, "#x\n" + line % name + "\n", compress_type=zipfile.ZIP_DEFLATED)
    assert [probe.downloads_folder(str(tmp_path), ab) for ab in ("zh-CN", "en-US", "it-IT", "de")] == [
        "\u4e0b\u8f7d", "Downloads", "Scaricati", "Downloads"]

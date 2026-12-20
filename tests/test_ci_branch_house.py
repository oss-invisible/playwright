"""scripts/ci_branch_house.py builds the wheelhouse that a branch round's A/B oracles read, with the same pip commands as the gate's py-deps job.

A round of a branch of this repository has no `py-deps` job (py-deps.yml reads its resolver from the repository that calls it, and this one has no `platform/ci/src/`), so
the six A/B jobs of e2e.yml died with "INVPW_PUBLISHED_PYTHON names no python". What the script must leave in the house is what `ci_published_set.install` and `.install_candidate`
read: `lock.txt` (the gate's lock byte for byte), the third-party wheels, `published/` with the two published wheels, and exactly ONE candidate wheel of each of the two packages in
the root. Held here with pip simulated (no process, no network): the commands and their flags, the shape of the house, where the core comes from, and a red with where/what/how for
each thing missing: no candidate wheel, two, a published folder without the two wheels, a missing lock, a pip that fails.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ci_branch_house as house_mod  # noqa: E402

GATE_BYTES = b"# gate lock\r\naioquic==1.8.0 \\\n    --hash=sha256:" + b"a" * 64 + b"\n"
PUBLISHED_BYTES = b"invisible-core==74.88.0 \\\n    --hash=sha256:" + b"b" * 64 + b"\n"


class FakePip:
    """Stands for subprocess.run: records each command, writes the wheels the real pip would write, and can be told to write others or to fail."""

    def __init__(self, published=("invisible_core-74.88.0-py3-none-any.whl", "invisible_playwright-0.64.1-py3-none-any.whl"),
                 built=("invisible_playwright-0.65.0-py3-none-any.whl",), indexed=("invisible_core-77.0.0-py3-none-any.whl",), fail_on=None):
        self.calls, self.published, self.built, self.indexed, self.fail_on = [], published, built, indexed, fail_on

    def __call__(self, cmd, **kw):
        assert cmd[1:3] == ["-m", "pip"], cmd
        args = cmd[3:]
        self.calls.append((args, kw.get("cwd")))
        if self.fail_on and self.fail_on in args[0]:
            return SimpleNamespace(returncode=1, stdout="", stderr="ERROR: THESE PACKAGES DO NOT MATCH THE HASHES")
        if args[0] == "download":
            target = Path(args[args.index("-d") + 1])
            if "-r" in args and Path(args[args.index("-r") + 1]).name == "published.txt":
                names = self.published
            elif "-r" in args:
                names = ("aioquic-1.8.0-py3-none-any.whl",)
            else:
                names = self.indexed
            for name in names:
                (target / name).write_bytes(b"w")
        elif args[0] == "wheel":
            for name in self.built:
                (Path(args[args.index("--wheel-dir") + 1]) / name).write_bytes(b"w")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


@pytest.fixture
def world(tmp_path):
    gate = tmp_path / "gate.txt"
    published = tmp_path / "published.txt"
    gate.write_bytes(GATE_BYTES)
    published.write_bytes(PUBLISHED_BYTES)
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    return SimpleNamespace(gate=gate, published=published, checkout=checkout, house=tmp_path / "py-deps", core_dir=tmp_path / "core-wheel")


def _build(world, fake, core_dir=None, version="77.0.0"):
    house_mod.build(world.house, core_dir, run=fake, installed_version=lambda: version, gate_lock=world.gate, published_lock=world.published, root=world.checkout)


def _core_dir(world, *names):
    world.core_dir.mkdir()
    for name in names:
        (world.core_dir / name).write_bytes(b"w")


def test_the_house_of_a_branch_round_is_the_one_the_two_installs_read(world):
    _core_dir(world, "invisible_core-77.0.0-py3-none-any.whl")
    fake = FakePip()
    _build(world, fake, world.core_dir)
    house = world.house
    assert (house / "lock.txt").read_bytes() == GATE_BYTES, "lock.txt is the gate's lock byte for byte"
    assert sorted(p.name for p in (house / "published").glob("*.whl")) == ["invisible_core-74.88.0-py3-none-any.whl", "invisible_playwright-0.64.1-py3-none-any.whl"]
    assert sorted(p.name for p in house.glob("*.whl")) == ["aioquic-1.8.0-py3-none-any.whl", "invisible_core-77.0.0-py3-none-any.whl", "invisible_playwright-0.65.0-py3-none-any.whl"]
    flags = ["download", "--only-binary=:all:", "--require-hashes", "--no-deps"]
    assert [args for args, _cwd in fake.calls] == [
        flags + ["-r", str(world.gate), "-d", str(house)],
        flags + ["-r", str(world.published), "-d", str(house / "published")],
        ["wheel", "--no-deps", "--wheel-dir", str(house), "."],
    ], "the two downloads of the gate's py-deps job with the flags it uses, then the wrapper built from this checkout; the core of the branch is copied, not downloaded"
    assert fake.calls[2][1] == str(world.checkout), "the wrapper is built from the root of the checkout"


def test_the_core_comes_from_the_index_at_the_installed_version_when_the_branch_left_no_wheel(world):
    fake = FakePip()
    _build(world, fake, world.core_dir, version="77.0.0")  # the folder does not exist: the pin is on the index
    assert (["download", "--only-binary=:all:", "--no-deps", "-d", str(world.house), "invisible-core==77.0.0"], None) in fake.calls
    assert [p.name for p in world.house.glob("invisible_core-*.whl")] == ["invisible_core-77.0.0-py3-none-any.whl"]


def test_a_core_wheel_dir_of_the_script_is_optional(world):
    fake = FakePip()
    _build(world, fake, None, version="77.0.0")
    assert any(args[-1] == "invisible-core==77.0.0" for args, _ in fake.calls)


def _red(world, fake, core_dir=None):
    with pytest.raises(house_mod.HouseError) as caught:
        _build(world, fake, core_dir)
    return str(caught.value)


def test_a_house_with_no_candidate_wheel_of_the_wrapper_is_red(world):
    message = _red(world, FakePip(built=()))
    assert "holds 0 candidate wheel(s) of invisible-playwright" in message and "exactly one is expected" in message and "Where:" in message and "How:" in message


def test_a_house_with_two_candidate_wheels_is_red(world):
    message = _red(world, FakePip(built=("invisible_playwright-0.65.0-py3-none-any.whl", "invisible_playwright-0.66.0-py3-none-any.whl")))
    assert "holds 2 candidate wheel(s) of invisible-playwright" in message and "0.65.0" in message and "0.66.0" in message


def test_two_wheels_of_the_core_in_the_folder_of_the_branch_are_red(world):
    _core_dir(world, "invisible_core-77.0.0-py3-none-any.whl", "invisible_core-77.0.1-py3-none-any.whl")
    message = _red(world, FakePip(), world.core_dir)
    assert "holds 2 wheel(s) of invisible-core" in message and "Where:" in message and "How:" in message


def test_a_published_folder_without_the_two_wheels_is_red(world):
    message = _red(world, FakePip(published=("invisible_core-74.88.0-py3-none-any.whl",)))
    assert "holds 0 wheel(s) of invisible-playwright" in message and "ci/py-lock/published.txt" in message


def test_a_house_without_its_lock_is_red(world):
    world.house.mkdir()
    (world.house / "published").mkdir()
    with pytest.raises(house_mod.HouseError) as caught:
        house_mod.check(world.house)
    assert "has no lock.txt" in str(caught.value) and "ci/py-lock/gate.txt" in str(caught.value)


def test_a_missing_lock_file_of_the_checkout_is_red_before_any_pip(world):
    world.gate.unlink()
    fake = FakePip()
    message = _red(world, fake)
    assert "gate.txt does not exist" in message and fake.calls == []


def test_a_pip_that_fails_is_red_with_its_command_and_its_output(world):
    message = _red(world, FakePip(fail_on="download"))
    assert "pip exit 1" in message and "python -m pip download" in message and "DO NOT MATCH THE HASHES" in message


def test_main_answers_1_for_a_finding_and_0_for_a_house(world, capsys):
    kwargs = dict(installed_version=lambda: "77.0.0", gate_lock=world.gate, published_lock=world.published, root=world.checkout)
    assert house_mod.main(["build", "--house", str(world.house)], run=FakePip(built=()), **kwargs) == 1
    assert "RED:" in capsys.readouterr().out
    assert house_mod.main(["build", "--house", str(world.house / "second")], run=FakePip(), **kwargs) == 0


def test_the_default_locks_are_the_files_of_the_repository():
    assert house_mod.GATE_LOCK == ROOT / "ci" / "py-lock" / "gate.txt" and house_mod.GATE_LOCK.is_file()
    assert house_mod.PUBLISHED_LOCK == ROOT / "ci" / "py-lock" / "published.txt" and house_mod.PUBLISHED_LOCK.is_file()

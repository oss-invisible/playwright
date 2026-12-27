"""The firefox-N release body points at the README's install block and restates
no install command of its own.

Known bad: until this the body carried `pip install invisible-playwright`, a
second copy of the README's command that nothing kept in step with it.
`scripts/gen_release_notes.py` writes the body of every firefox-N release (the
engine's publish workflow checks this repository out to run it).
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _module():
    spec = importlib.util.spec_from_file_location("gen_release_notes",
                                                  ROOT / "scripts" / "gen_release_notes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_body_points_at_the_readme_install_block_and_restates_no_command():
    mod = _module()
    body = mod.build_body("firefox-50", "0123456789abcdef", ["A change"], "151.0")
    assert mod.INSTALL_DOC in body
    assert not re.search(r"(?m)^\s*(pip|uv|uvx|pipx)\s", body), body


def test_the_readme_has_the_install_section_the_body_points_at():
    mod = _module()
    anchor = mod.INSTALL_DOC.rsplit("#", 1)[1]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert re.search(r"(?m)^## %s\s*$" % re.escape(anchor.capitalize()), readme), (
        "the README has no section the release body's link lands on")


CHANGELOG = """# Changelog

## [Unreleased]

### Fixed
- a fix not yet in a release of the wrapper

## [80.71.0] - 2027-01-10

### Changed
- the engine is Firefox 162,
  on two lines

## [79.70.0] - 2026-12-26

### Fixed
- a change of the release before

[Unreleased]: https://example.invalid/compare
"""


def _run(tmp_path, capsys, monkeypatch, changelog, *argv):
    mod = _module()

    def no_network(url, token):
        raise AssertionError("the changelog path asked the network for " + url)

    monkeypatch.setattr(mod, "_api", no_network)
    path = tmp_path / "CHANGELOG.md"
    path.write_text(changelog, encoding="utf-8")
    argv = [str(path) if a == "CHANGELOG.md" else a for a in argv]
    code = mod.main(argv)
    return code, capsys.readouterr().out


def test_the_text_of_a_release_is_the_changelog_of_its_engine_number(tmp_path, capsys, monkeypatch):
    code, body = _run(tmp_path, capsys, monkeypatch, CHANGELOG,
                      "--tag", "firefox-80", "--changelog", "CHANGELOG.md", "--firefox-version", "162.0")
    assert code == 0
    assert "What changed since firefox-79:" in body
    assert "- a fix not yet in a release of the wrapper" in body
    assert "- the engine is Firefox 162,\n  on two lines" in body
    assert "a change of the release before" not in body
    assert "example.invalid" not in body
    assert "Built from" not in body


@pytest.mark.parametrize("changelog, argv, says", [
    ("# Changelog\n\n## [Unreleased]\n\n## [79.70.0]\n\n- old\n",
     ["--tag", "firefox-80", "--changelog", "CHANGELOG.md"], "lists nothing for firefox-80"),
    (CHANGELOG, ["--tag", "firefox-80", "--current", "0" * 40], "takes its text from the changelog"),
    (CHANGELOG, ["--tag", "firefox-80", "--changelog", "CHANGELOG.md", "--current", "0" * 40],
     "do not go with it"),
])
def test_a_release_without_its_text_stops_the_run(tmp_path, capsys, monkeypatch, changelog, argv, says):
    with pytest.raises(SystemExit) as stop:
        _run(tmp_path, capsys, monkeypatch, changelog, *argv)
    assert stop.value.code != 0
    err = capsys.readouterr()
    assert says in err.err
    assert err.out == ""


@pytest.mark.parametrize("line", [
    "built from oss-invisible/engine",
    "the code is in https://github.com/OSS-invisible/Engine/commit/x",
    "moved to the engine repository",
    "the engine repo holds it",
    "Built from firefox_antidetect_patch @74c1be24",
    "fixed in commit 74c1be2",
    "since 74c1be244d24",
    "since " + "0123456789abcdef" * 2 + "01234567",
])
def test_no_public_note_names_the_code_repository_or_a_commit(tmp_path, capsys, monkeypatch, line):
    changelog = f"# Changelog\n\n## [Unreleased]\n\n### Changed\n- {line}\n"
    with pytest.raises(SystemExit) as stop:
        _run(tmp_path, capsys, monkeypatch, changelog,
             "--tag", "firefox-80", "--changelog", "CHANGELOG.md", "--firefox-version", "162.0")
    assert stop.value.code != 0
    err = capsys.readouterr()
    assert "does not name the code repository" in err.err
    assert err.out == ""


def test_the_words_of_an_ordinary_change_are_not_taken_for_a_commit(tmp_path, capsys, monkeypatch):
    changelog = ("# Changelog\n\n## [Unreleased]\n\n### Fixed\n"
                 "- the browser engine reports 0x8007000e and ed25519, sha256 and 1234567890\n"
                 "- oss-invisible/engine-notes is another name\n")
    code, body = _run(tmp_path, capsys, monkeypatch, changelog,
                      "--tag", "firefox-80", "--changelog", "CHANGELOG.md", "--firefox-version", "162.0")
    assert code == 0
    assert "0x8007000e" in body


def test_a_release_up_to_79_still_lists_the_commits(capsys, monkeypatch):
    mod = _module()
    monkeypatch.setattr(mod, "_api", lambda url, token: {
        "commits": [{"commit": {"message": "Fix a thing.\n\nbody"}},
                    {"commit": {"message": "docs: not listed"}}]})
    assert mod.main(["--tag", "firefox-79", "--current", "b" * 40, "--prev-sha", "a" * 40,
                     "--firefox-version", "159.0"]) == 0
    body = capsys.readouterr().out
    assert "- Fix a thing" in body and "not listed" not in body
    assert "@bbbbbbbb" in body

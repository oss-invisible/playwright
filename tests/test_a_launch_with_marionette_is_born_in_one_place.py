"""Every launch that starts Marionette is born in ``_marionette``, with ``remote.prefs.recommended`` false.

With its recommended prefs Marionette changes the browser it drives (``remote/shared/RecommendedPreferences.sys.mjs``): the focus test mode on, the popup blocker, the feeds of the new tab, the
thumbnails, the captive portal and connectivity services, Safe Browsing and translations off. What a test reads there is neither the product nor the Firefox of a user. A launch that writes the
arguments of Marionette by hand has the prefs of its author, who can forget that one. The twins of retail of the oracle lab keep the recommended prefs on purpose
(``_dualstack_cells.CellRetailSession(marionette_recommended=True)``): the files that ask for it are named here.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import _marionette
import _reference_profile

HERE = Path(__file__).resolve()
REPO = HERE.parents[1]
FOLDERS = ("tests", "wpt_bank", "scripts")
ARGUMENTS = {"-marionette", "--marionette", "-remote-allow-system-access", "--remote-allow-system-access"}
#: The one place that writes them, and the two files that name them to READ the command line of a process.
NAMING = {"tests/_marionette.py", "tests/_dualstack_machine_resolver.py", "tests/test_the_questions_of_ours_that_retail_has_no_counterpart_of_are_three_declared_groups.py"}
#: The one place that passes ``recommended=`` on: the retail session of the oracle lab.
PASSING_ON = "tests/_dualstack_cells.py"
#: The files whose retail twin keeps the recommended prefs of Marionette.
KEEPING = {
    "tests/_proxy_lab.py",
    "tests/test_a_page_loads_behind_a_proxy_that_takes_the_name_when_the_lookup_of_the_name_gets_no_answer_e2e.py",
    "tests/test_a_windows_host_without_native_https_records_connects_as_retail_e2e.py",
    "tests/test_dualstack_cells.py",
    "tests/test_the_channel_asks_the_https_record_of_its_origin_as_retail_e2e.py",
    "tests/test_the_retail_reference_of_remote_cli46_is_started_with_first_startup.py",
    "tests/test_the_road_follows_the_exit_against_retail_e2e.py",
    "tests/test_the_zone_follows_the_exit_against_retail_e2e.py",
}


def _sources() -> dict[str, str]:
    return {path.relative_to(REPO).as_posix(): path.read_text(encoding="utf-8") for folder in FOLDERS for path in sorted((REPO / folder).rglob("*.py")) if path != HERE}


def _by_hand(name: str, source: str) -> list[int]:
    """The lines of ``source`` that start Marionette another way: an argument of it written out, a ``MARIONETTE_ARGS`` of its own, the private ``_ARGS``, a name taken out of the module,
    or a ``recommended=`` passed to it."""
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            words = node.value.split()
            if name not in NAMING and ARGUMENTS.intersection(words) and all(word.startswith("-") for word in words):
                lines.append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == "_ARGS" and getattr(node.value, "id", None) == "_marionette":
            lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and (node.module == "_marionette" or "MARIONETTE_ARGS" in [alias.name for alias in node.names]):
            lines.append(node.lineno)
        elif isinstance(node, ast.Import) and any(alias.name == "_marionette" and alias.asname for alias in node.names):
            lines.append(node.lineno)
        elif getattr(node, "id", getattr(node, "attr", None)) == "MARIONETTE_ARGS":
            lines.append(node.lineno)
        elif isinstance(node, ast.Call) and name != PASSING_ON and getattr(getattr(node.func, "value", None), "id", None) == "_marionette" and any(k.arg == "recommended" for k in node.keywords):
            lines.append(node.lineno)
    return sorted(set(lines))


def _keeps(source: str) -> bool:
    """Whether ``source`` asks a retail session to keep the recommended prefs (anything but the literal False)."""
    return any(k.arg == "marionette_recommended" and not (isinstance(k.value, ast.Constant) and k.value.value is False)
               for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call) for k in node.keywords)


def test_no_launch_starts_marionette_outside_the_one_place():
    found = {name: _by_hand(name, source) for name, source in _sources().items()}
    offenders = {name: lines for name, lines in found.items() if lines}
    assert not offenders, "launches with Marionette written by hand (use tests/_marionette.py): %r" % offenders


def test_only_the_twins_of_the_oracle_lab_keep_the_recommended_prefs():
    assert {name for name, source in _sources().items() if _keeps(source)} == KEEPING


def test_the_checks_see_a_launch_written_by_hand():
    assert _by_hand("tests/test_x.py", 'launch_case(b, c, extra_args=["-marionette"], extra_prefs={"marionette.port": 0})\n') == [1]
    assert _by_hand("tests/_x.py", 'ARGS = "-marionette -remote-allow-system-access"\n') == [1]
    assert _by_hand("tests/_x.py", 'subprocess.Popen([exe, "-no-remote", *_marionette._ARGS])\n') == [1]
    assert _by_hand("tests/_x.py", "from _marionette import command\n") == [1]
    assert _by_hand("tests/_x.py", "import _marionette as born\n") == [1]
    assert _by_hand("tests/_x.py", "from _stock_twin import MARIONETTE_ARGS\n") == [1]
    assert _by_hand("tests/test_x.py", "launch_case(b, c, extra_args=MARIONETTE_ARGS, extra_prefs=PREFS)\n") == [1]
    assert _by_hand("tests/test_x.py", "launch_case(b, c, extra_args=twin.MARIONETTE_ARGS)\n") == [1]
    assert _by_hand("tests/_x.py", "_marionette.command(exe, profile, prefs, recommended=True)\n") == [1]
    assert _by_hand(PASSING_ON, "_marionette.command(exe, profile, prefs, recommended=kept)\n") == []
    assert _by_hand("tests/test_x.py", 'launch_case(b, c, **_marionette.launch(PREFS))\nsay("ours is launched with -marionette")\n') == []
    assert _keeps("Session(exe, marionette_recommended=True)\n") and _keeps("Session(exe, marionette_recommended=kept)\n")
    assert not _keeps("Session(exe, marionette_recommended=False)\n")


def test_a_launch_born_there_has_the_recommended_prefs_off(tmp_path):
    asked = {"remote.prefs.recommended": True, "marionette.port": None, "a.b": 1}
    held = {"remote.prefs.recommended": False, "marionette.port": 0, "a.b": 1}
    ours, stock = _marionette.launch(asked), _marionette.stock_launch(asked)
    # A reference (stock) also has the notices seen; ours takes them from the core.
    assert ours["extra_prefs"] == held and stock["firefox_user_prefs"] == _reference_profile.prefs(held)
    assert ours["extra_args"] == stock["args"] == ["-marionette", "-remote-allow-system-access"]
    assert _marionette.launch()["extra_prefs"] == {"marionette.port": 0, "remote.prefs.recommended": False}
    argv = _marionette.command("firefox", tmp_path, asked, "-first-startup")
    assert argv == ["firefox", "-no-remote", "-profile", str(tmp_path), "-marionette", "-remote-allow-system-access", "-first-startup", "about:blank"]
    written = sorted(_reference_profile.prefs(held).items())
    assert (tmp_path / "user.js").read_text(encoding="utf-8") == "".join("user_pref(%s, %s);\n" % (json.dumps(name), json.dumps(value)) for name, value in written)
    _marionette.command("firefox", tmp_path, asked, recommended=True)
    assert 'user_pref("remote.prefs.recommended", true);\n' in (tmp_path / "user.js").read_text(encoding="utf-8")


def test_a_launch_born_there_may_read_the_chrome():
    """Without the variable the first script of the chrome is refused ("System access is required"), whatever the arguments of the launch say. Asked in a process
    that does not have it, so the answer is of this module and not of the runner."""
    env = {name: value for name, value in os.environ.items() if name != "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"}
    asked = "import os, _marionette; print(os.environ.get('MOZ_REMOTE_ALLOW_SYSTEM_ACCESS'))"
    done = subprocess.run([sys.executable, "-c", asked], cwd=str(HERE.parent), env=env, capture_output=True, text=True, timeout=60)
    assert done.stdout.split() == ["1"], done.stdout + done.stderr

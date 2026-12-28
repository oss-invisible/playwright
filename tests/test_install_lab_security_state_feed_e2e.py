"""A launch with a new engine over old security state, against the real feed of Mozilla.

The one test of the install lab that reads data of the day: the security state the core downloads. Its verdict is never reused, so it has a file of its own,
run by the job ``install-feed`` of ``.github/workflows/tests.yml`` (``install-lab.yml`` with ``feed``). The machine and the server are those of
``tests/_install_machine.py``.

    INVPW_E2E_WHEEL=dist/<wheel> pytest tests/test_install_lab_security_state_feed_e2e.py -m e2e -o addopts=""
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path

import _install_machine as um
import pytest

pytest_plugins = ["_install_machine"]          # the machine, the server, the venv and the page fixtures
pytestmark = [pytest.mark.e2e, pytest.mark.timeout(900)]


def test_a_launch_of_a_new_engine_over_old_security_state_makes_it_again(machine, page_url):
    """A launch with a new engine and security state of ten days or more ran with empty or old data (registry C113 to C115). This test asks the real feed of
    Mozilla: only GitHub is redirected."""
    env = {k: v for k, v in machine.env.items() if k != "STEALTHFOX_SECURITY_STATE"}
    um.launch(machine, page_url, env)
    root = Path(um._ask(machine.python, "from invisible_core._security_state import _root; print(_root())", env))
    now = datetime.datetime.now(datetime.UTC)
    then = (now - datetime.timedelta(days=11)).strftime("%Y-%m-%dT%H:%M:%SZ")
    other = "generated-19700101000000"           # the generation of an engine that is not this one
    aged = []
    for manifest in root.glob("*/*.json"):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if "collections" not in data or "updated_utc" not in data:
            continue
        data["updated_utc"] = then
        manifest.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        for generation in list(manifest.parent.glob("generated-*")):
            result = generation / "securitystate-result.json"
            made = json.loads(result.read_text(encoding="utf-8"))
            made["generated_utc"] = then
            result.write_text(json.dumps(made), encoding="utf-8")
            generation.rename(manifest.parent / other)
            aged.append(manifest.parent / other)
    assert aged, f"the first launch left no security state in {root}"
    said = um.launch(machine, page_url, env)
    fresh = [json.loads((g / "securitystate-result.json").read_text(encoding="utf-8")).get("generated_utc", "")
             for g in root.glob("*/generated-*") if g.name != other]
    assert any(stamp > then for stamp in fresh), (fresh, said[-3000:])
    assert "the security state was generated" not in said, said[-3000:]

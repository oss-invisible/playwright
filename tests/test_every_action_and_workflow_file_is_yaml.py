"""Every composite action and every workflow of the repository loads with a YAML parser.

GitHub reads ``action.yml`` only when a job reaches the step that uses it, so an action that is not YAML stays green until a round needs it: the verdict of the two looks did not
start on the round that asked for it, because an unquoted description held ``: ``. A workflow GitHub cannot read is skipped, not red."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FILES = sorted(path.relative_to(ROOT).as_posix() for pattern in (".github/actions/*/action.yml", ".github/workflows/*.yml") for path in ROOT.glob(pattern))


def test_a_plain_value_that_holds_a_colon_is_refused_by_the_parser():
    with pytest.raises(yaml.YAMLError):
        yaml.safe_load("description: true or false: the judge reads no ref.\n")


def test_the_files_are_found():
    assert any(name.startswith(".github/actions/") for name in FILES) and any(name.startswith(".github/workflows/") for name in FILES)


def test_every_file_loads_as_a_mapping():
    wrong = []
    for name in FILES:                       # one case for all of them: a new workflow does not move the count of the suite
        try:
            loaded = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            wrong.append("%s: %s" % (name, " ".join(str(exc).split())))
            continue
        if not (isinstance(loaded, dict) and loaded):
            wrong.append("%s: loads as %s, not as a mapping" % (name, type(loaded).__name__))
    assert wrong == []

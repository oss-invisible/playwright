"""Every retail run of the dual-stack lab trusts the CA of the lab through files that are in its profile before it starts, never by an import made after it started (``_dualstack_cells.open_retail``).

THE KNOWN-BAD INPUT. ``open_retail`` gave ``CellRetailSession`` the bundle of the lab as ``trusted_ca``, which imports the roots through Marionette once the browser runs. A browser that makes a TLS connection to
the lab at start can lose against its own trust cache: ``NSSCertDBTrustDomain::GetCertTrust`` inserts the trust it read on the socket thread after ``ClearTrustCache`` of the import has run (the cause is written at
``CellRetailSession``). The lab answers the two production names of Remote Settings, so every retail browser opens such a connection at start, not only the one that has DoH on.

What is held, with no browser: a retail run whose case has a ``ca_bundle`` is given the files ``prepare_trust_model`` made from that bundle (``trust_model``) and no ``trusted_ca``; the model is made in the
process that runs the cell (on Linux it runs inside the namespace of its network) by the retail executable, and it is removed when the run ends; a case with no bundle prepares nothing; a model that could not
be made is a failed launch with its words and no browser. The ours side keeps its path (``trusting_profile``).
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402

pytestmark = pytest.mark.unit


def _case(**fields: Any) -> Dict[str, Any]:
    return cells.parse_case(dict({"name": "unit"}, **fields), "retail")


@pytest.fixture
def stand_in(monkeypatch: pytest.MonkeyPatch) -> Dict[str, Any]:
    """The retail session and ``prepare_trust_model`` replaced by recorders; no browser anywhere."""
    seen: Dict[str, Any] = {"prepared": [], "sessions": []}

    class Session(cells.CellRetailSession):
        def __enter__(self) -> "Session":
            seen["sessions"].append({"trusted_ca": self.trusted_ca, "trust_model": self.trust_model, "model_exists_at_start": self.trust_model is not None and Path(self.trust_model).is_dir()})
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

    def prepare(executable: str, bundle: str, model: Path) -> Path:
        seen["prepared"].append((executable, bundle, Path(model)))
        if seen.get("fail"):
            raise RuntimeError(seen["fail"])
        Path(model).mkdir(parents=True, exist_ok=True)
        return Path(model)

    monkeypatch.setattr(cells, "CellRetailSession", Session)
    monkeypatch.setattr(cells, "prepare_trust_model", prepare)
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "measure_tabs", lambda opened, case, record: seen.setdefault("measured", True))
    return seen


def test_a_retail_run_with_a_ca_is_given_the_files_of_a_model_and_imports_nothing_after_its_start(stand_in: Dict[str, Any]) -> None:
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _case(ca_bundle="lab-ca.pem"), record)
    assert record["launch"] == {"ok": True, "error": None}, record["launch"]
    (session,) = stand_in["sessions"]
    assert session["trusted_ca"] is None, "the roots were imported through Marionette after the start: a connection to the lab at start can lose against the trust cache"
    assert session["trust_model"] is not None and session["model_exists_at_start"], "the files that trust the CA were not in the profile when the browser started"
    (executable, bundle, model), = stand_in["prepared"]
    assert (executable, bundle) == ("firefox", "lab-ca.pem") and Path(session["trust_model"]) == model, "the model is made by the retail executable from the bundle of the case, and it is the one the session got"
    assert record["tls"] == cells.TLS_RETAIL_CA, "the record still says that the CA is trusted"
    assert not model.exists(), "the directory of the model is removed when the run ends"


def test_a_retail_run_with_no_ca_prepares_no_model(stand_in: Dict[str, Any]) -> None:
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _case(), record)
    (session,) = stand_in["sessions"]
    assert stand_in["prepared"] == [] and session["trust_model"] is None and session["trusted_ca"] is None
    assert record["tls"] == cells.TLS_RETAIL


def test_a_model_that_could_not_be_made_is_a_failed_launch_with_its_words_and_no_browser(stand_in: Dict[str, Any]) -> None:
    stand_in["fail"] = "the retail browser that imported the roots of lab-ca.pem wrote no cert9.db in its profile"
    record = cells.new_record("retail", "unit")
    cells.run_side("retail", _case(ca_bundle="lab-ca.pem"), record)
    assert record["launch"]["ok"] is False and "cert9.db" in record["launch"]["error"]["message"], record["launch"]
    assert stand_in["sessions"] == [] and record["visits"] == [] and "measured" not in stand_in, "no browser was started on a profile that trusts nothing"


def test_the_model_of_every_retail_run_is_its_own_directory(stand_in: Dict[str, Any]) -> None:
    for _ in range(2):
        cells.run_side("retail", _case(ca_bundle="lab-ca.pem"), cells.new_record("retail", "unit"))
    first, second = stand_in["prepared"][0][2], stand_in["prepared"][1][2]
    assert first != second, "two runs share a model directory"


def test_ours_keeps_its_own_path_to_the_same_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """``trusting_profile`` (ours) is not the function of the retail side and is called for a case that has a bundle: the two sides trust the lab by the same kind of files."""
    calls: List[str] = []
    monkeypatch.setattr(cells, "prepare_trust_model", lambda executable, bundle, model: calls.append(bundle) or Path(model))
    monkeypatch.setattr(cells.retail, "retail_executable", lambda: "firefox")
    monkeypatch.setattr(cells, "copy_trust_model", lambda model, profile: Path(profile))
    import contextlib

    with contextlib.ExitStack() as stack:
        profile = cells.trusting_profile(stack, cells.parse_case({"name": "unit", "ca_bundle": "lab-ca.pem"}, "ours"))
    assert calls == ["lab-ca.pem"] and profile is not None

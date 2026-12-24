"""`add_script_tag(content=)` of a context with `bypass_csp`: what is given an address and waited for, what is not.

A data block fires neither `load` nor `error`: given a `blob:` address and waited for, the call never came back.
Speculation rules are a data block in a release Firefox: `dom.speculation_rules.enabled` is Nightly only
(StaticPrefList.yaml:5369) and `ScriptElement::MaybeProcessScript` leaves the unknown type (ScriptElement.cpp:264-282).
"""
from __future__ import annotations

import pytest

from invisible_playwright._juggler import server as juggler


class _Injected:
    """The two calls `_add_tag_past_policy` makes, written down."""

    def __init__(self) -> None:
        self.made = []
        self.addresses = []

    def evaluate_in_caller(self, frame_id, expression, by_value=True):
        self.made.append(expression)
        return "blob:http://page/1"

    def call(self, frame_id, declaration, tag, address, text, kind, shown, **options):
        self.addresses.append(address)
        return "object-1"


def _add(monkeypatch, kind):
    monkeypatch.setattr(juggler, "ElementHandleDispatcher",
                        lambda *args: type("Handle", (), {"channel": "handle"}))
    frame = type("Frame", (), {"frame_id": "frame-1", "server": None, "injected": _Injected()})()
    juggler.FrameDispatcher._add_tag_past_policy(frame, "script", None, "1", kind)
    return frame.injected


@pytest.mark.unit
@pytest.mark.parametrize("kind", [
    "application/json", "application/ld+json", "text/template", "text/javascript;charset=utf-8", "  ", "modules",
    "speculationrules"])
def test_a_data_block_goes_in_with_its_text_and_nothing_waits_for_it(monkeypatch, kind):
    injected = _add(monkeypatch, kind)
    # no address: the declaration writes the text and has no event to wait for
    assert injected.addresses == [None] and injected.made == []


@pytest.mark.unit
@pytest.mark.parametrize("kind", ["text/javascript", " Application/JavaScript\n", "module", "MODULE"])
def test_a_type_that_runs_goes_as_a_blob(monkeypatch, kind):
    injected = _add(monkeypatch, kind)
    assert injected.addresses == ["blob:http://page/1"]
    assert [made.split("(")[0] for made in injected.made] == ["URL.createObjectURL", "URL.revokeObjectURL"]


@pytest.mark.unit
@pytest.mark.parametrize("kind", ["importmap", " ImportMap "])
def test_what_the_policy_reads_and_has_no_address_is_refused_before_anything_is_made(monkeypatch, kind):
    with pytest.raises(juggler.ProtocolException, match="bypass_csp"):
        _add(monkeypatch, kind)

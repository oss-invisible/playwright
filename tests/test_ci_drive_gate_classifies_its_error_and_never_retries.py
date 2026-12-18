"""The drive gate runs once, and classifies its error: BLOCKED (the anti-block guard expired) or FAILED.

The gate used to run `_drive` up to three times when the error text held "timeout", "target closed" and the like. A
timeout under load then became a green on the second attempt: the gate's outcome depended on how loaded the runner was,
not on the binary. Now an outcome is decided on events: one call, no retry; a time limit survives only as the guard
(GUARD_MS), whose expiry is Playwright's TimeoutError and prints `DRIVE GATE BLOCKED`; every other error prints
`DRIVE GATE FAILED`. Both exit 1. These tests replace `_drive` with a fake; they launch no browser.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_GATE = Path(__file__).resolve().parents[1] / "scripts" / "ci_drive_gate.py"
UA = "Mozilla/5.0 Firefox/140.0"


def _load():
    spec = importlib.util.spec_from_file_location("ci_drive_gate_under_classification_test", _GATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake(errors):
    """A _drive that raises each of errors in turn, then returns the UA; .calls counts its calls."""
    def drive(exe, url, level):
        drive.calls += 1
        if errors and drive.calls <= len(errors):
            raise errors[drive.calls - 1]
        return UA
    drive.calls = 0
    return drive


@pytest.mark.unit
def test_a_timeout_is_not_retried_into_a_green(monkeypatch):
    gate = _load()
    fake = _fake([RuntimeError("Page.goto: Timeout 30000ms exceeded.")])
    monkeypatch.setattr(gate, "_drive", fake)
    assert gate.main("firefox", "smoke") == 1
    assert fake.calls == 1


@pytest.mark.unit
def test_a_guard_that_expires_is_a_declared_blocked_red(monkeypatch, capsys):
    gate = _load()
    timeout_error = type("TimeoutError", (Exception,), {})   # the name of playwright's TimeoutError
    fake = _fake([timeout_error("Page.goto: Timeout 180000ms exceeded.")])
    monkeypatch.setattr(gate, "_drive", fake)
    assert gate.main("firefox", "smoke") == 1
    assert "DRIVE GATE BLOCKED [smoke]" in capsys.readouterr().err
    assert fake.calls == 1


@pytest.mark.unit
def test_an_assertion_is_a_failure_not_a_block(monkeypatch, capsys):
    gate = _load()
    monkeypatch.setattr(gate, "_drive", _fake([AssertionError("DOM/JS roundtrip failed")]))
    assert gate.main("firefox", "smoke") == 1
    err = capsys.readouterr().err
    assert "DRIVE GATE FAILED [smoke] at launch: DOM/JS roundtrip failed" in err and "BLOCKED" not in err

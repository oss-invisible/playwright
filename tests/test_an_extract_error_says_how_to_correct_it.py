"""Every script that extracts a retail value refuses with where and what, then
how to correct it and which rule: the message is what a person reads when the
round is red, and "lacks a reading" alone does not say what to do."""
from __future__ import annotations

import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import extract_retail_maximized_cells as maximized_cells  # noqa: E402
import extract_retail_password_mask as password_mask  # noqa: E402
import extract_retail_popup_move_resize as popup_move_resize  # noqa: E402
import extract_retail_popup_sizes as popup_sizes  # noqa: E402
import extract_retail_restored_window as restored_window  # noqa: E402
import extract_retail_syscolors as syscolors  # noqa: E402
import extract_retail_window_formula as window_formula  # noqa: E402


def _a_file(folder):
    path = folder / "raw.json"
    path.write_text("{}", encoding="utf-8")
    return path


@pytest.mark.parametrize("script, call, what", [
    (popup_sizes, lambda tmp: popup_sizes.extract_display(tmp, "dpr1.0", "1920x1080", 1.0), "missing "),
    (maximized_cells, lambda tmp: maximized_cells.read_cell(_a_file(tmp), 1.0, "1920x1080", "0" * 64), "meta.json lists"),
    (popup_move_resize, lambda tmp: popup_move_resize.read_step({}, "the raw file"), "the raw file has no step"),
    (window_formula, lambda tmp: window_formula.read_launch(tmp, "dpr1.0", "1920x1080", 1.0, "a"), "missing "),
    (password_mask, lambda tmp: password_mask.build(tmp, "0" * 40), "missing "),
    (restored_window, lambda tmp: restored_window.rows_of({}, "the capture"), "the capture has no step"),
    (syscolors, lambda tmp: syscolors.read_capture(tmp, []), "missing "),
], ids=["popup_sizes", "maximized_cells", "popup_move_resize", "window_formula",
        "password_mask", "restored_window", "syscolors"])
def test_a_refusal_says_where_what_how_to_correct_and_which_rule(tmp_path, script, call, what):
    with pytest.raises(script.ExtractError) as caught:
        call(tmp_path)
    message = str(caught.value)
    assert what in message, message
    assert "To correct: " in message and "capture" in message.split("To correct: ", 1)[1], message
    assert "Rule: a retail value is read from the capture" in message, message

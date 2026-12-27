"""The cell of a proxy that takes the name (``test_a_page_loads_behind_a_proxy_that_takes_the_name_when_the_lookup_of_the_name_gets_no_answer_e2e.py``) reads the order of the CONNECTs each proxy was sent, with no browser and no lab.

What is held: the declared difference is a CONNECT of a LOOKUP (the host of a DNS-over-HTTPS provider) ahead of the CONNECT of the page, and retail Firefox 162 sends none (stock-test: tests/test_a_page_loads_behind_a_proxy_that_takes_the_name_when_the_lookup_of_the_name_gets_no_answer_e2e.py::test_behind_a_socks5_proxy_that_takes_the_name_the_page_loads_when_the_lookup_of_the_name_gets_no_answer). What retail does send ahead of the page behind a proxy
that takes every name is its own background (the settings of Firefox, the signatures of its content: run 50727996117 of the candidate 16, retail's ``firefox.settings.services.mozilla.com``, ``firefox-settings-attachments.cdn.mozilla.net``
and ``content-signature-2.cdn.mozilla.net`` ahead of the page, in the four cells), which is no lookup and is no reason for the cell to be red.
"""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest

cell = importlib.import_module("test_a_page_loads_behind_a_proxy_that_takes_the_name_when_the_lookup_of_the_name_gets_no_answer_e2e")

ECHOES = cell.Echoes(frozenset({"api.ipify.org", "checkip.amazonaws.com"}), Path("a-bundle.pem"))


def test_the_class_of_a_name_is_page_echo_lookup_or_other():
    assert cell._class_of(cell.HOST, ECHOES) == "page"
    assert cell._class_of("api.ipify.org", ECHOES) == "echo"
    assert cell._class_of("mozilla.cloudflare-dns.com", ECHOES) == "lookup"
    assert cell._class_of("firefox.settings.services.mozilla.com", ECHOES) == "other"
    assert cell._class_of("content-signature-2.cdn.mozilla.net", ECHOES) == "other"


@pytest.mark.parametrize("retail_order", [
    ["other:443", "other:443", "other:443", "other:443", "other:443", "page:80"],
    ["other:443", "page:443", "page:443"],
    ["page:80", "other:443", "page:80"],
])
def test_the_background_of_retail_ahead_of_the_page_is_no_lookup(retail_order):
    cell._declared_difference("socks5", "fast", ["echo:443", "lookup:443", "lookup:443", "other:443", "page:80"], retail_order)


def test_a_lookup_of_retail_ahead_of_the_page_is_red():
    with pytest.raises(AssertionError, match="retail behind the socks5 proxy \\(fast\\) sent a CONNECT of a lookup ahead of the CONNECT of the page"):
        cell._declared_difference("socks5", "fast", ["lookup:443", "page:80"], ["other:443", "lookup:443", "page:80"])


def test_a_lookup_of_retail_after_the_page_is_not_ahead_of_it():
    cell._declared_difference("http", "mute", ["lookup:443", "page:443"], ["page:443", "lookup:443"])


@pytest.mark.parametrize("ours_order", [
    ["echo:443", "other:443", "other:443", "page:80"],
    ["echo:443", "page:80", "lookup:443"],
])
def test_ours_with_no_lookup_ahead_of_the_page_is_the_declared_difference_gone(ours_order):
    with pytest.raises(AssertionError, match="is gone"):
        cell._declared_difference("socks5", "fast", ours_order, ["other:443", "page:80"])

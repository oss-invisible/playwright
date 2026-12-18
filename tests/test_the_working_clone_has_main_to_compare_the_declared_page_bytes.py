"""A test of the clone it runs in: ``origin/main`` is a ref only in a clone that fetched it.

``tests/data/page_bytes_windows_declared.json`` declares, key by key, the text that ours draws with other bytes than stock Firefox on Windows. It may only
shorten: it can be changed together with the test that reads it, so it is read from MAIN (``git show origin/main:...``). The first version, when main has no
such file, is free. The checkout of the candidate job has no ``origin/main`` and the pull-request job fetches it (``tests.yml``): this file is a file of the
environment of ``tests/test_the_unit_suite_is_accounted_for.py``, and the rule itself is tested with injected contents of main in
``tests/test_the_host_keys_of_the_page_bytes_are_stock_or_declared.py``. A clone without ``origin/main`` is red here, never a skip: a comparison that compares
nothing is not a green.
"""
from __future__ import annotations

import pytest

import _page_bytes as pb

pytestmark = pytest.mark.unit


def test_the_declared_page_bytes_only_shorten_against_main():
    status, main = pb.main_declared()
    found = pb.shrink_problems(pb.load_declared(), main, status)
    assert found == [], "\n".join(found)

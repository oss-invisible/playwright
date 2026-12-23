"""Every badly behaved site of the table of ``_broken_sites``, behind a SOCKS5 proxy: ours does what retail Firefox does."""
from __future__ import annotations

import pytest

import _broken_sites as sites

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def road(firefox_binary, tmp_path_factory):
    built = sites.Road("socks5", firefox_binary, tmp_path_factory.mktemp("broken-sites"))
    yield built
    built.close()


@pytest.mark.parametrize("row", sites.rows_of_this_part("proxy"))
def test_a_broken_site_is_like_retail(road, row):
    found = sites.judge(road, sites.ROWS[row])
    assert not found, "\n".join(found)

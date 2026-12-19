"""Prove that the cell ``direct-cli4`` runs on Windows in a lab whose adapter has IPv4 only and is read with the same checks as on Linux.
It lives in a file that imports only the lab and the matrix, because the regression registry runs it on the code from before its fix, where the other helpers of this folder are newer than that lab.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_lab as lab  # noqa: E402
import _dualstack_matrix as m  # noqa: E402

pytestmark = pytest.mark.unit

SITE_PORT, HINT_PORT, STUN_PORT, ECHO_PORT, PLAIN_PORT, PLAIN_PAGE_PORT = 40001, 443, 40002, 40003, 40004, 40005
FAKE_HOST = lab.PROXY_LAN4


def fake_ports() -> m.Ports:
    return m.Ports(SITE_PORT, HINT_PORT, STUN_PORT, ECHO_PORT, {r.name: (FAKE_HOST, 41000 + n) for n, r in enumerate(m.all_roads())}, PLAIN_PORT, PLAIN_PAGE_PORT)


def test_direct_cli4_runs_on_windows_in_a_lab_with_ipv4_only_and_reads_all_it_reads_on_linux():
    """The cell has one definition for both systems (the same id, network, reference, expectation and checks); Windows gives it no missing slot and no missing configuration, and names the home its lab is made for."""
    cell = m.cell_by_id("direct-cli4")
    windows, linux = m.perimeter(cell, "windows"), m.perimeter(cell, "linux")
    assert windows.runs and windows.skip_slots == () and windows.why_os == () and windows.lab_home == "cli4", windows
    assert linux == m.Perimeter() and linux.lab_home == lab.DUAL_STACK
    assert (cell.net, cell.ref_family, cell.ref_udp, cell.expect_v6, cell.checks) == ("cli4", m.Reference("cli4", "standard"), None, False, ("declaration", "zone"))
    asks_another_home = {c.id: m.perimeter(c, "windows").lab_home for c in m.cells_catalogue() if m.perimeter(c, "windows").lab_home != lab.DUAL_STACK}
    assert asks_another_home == {"direct-cli4": "cli4", "socks5-names-only": "cli4", "http-names-only": "cli4", "names-only-literal": "cli4"}, "only direct-cli4 and the cells behind a proxy that takes names only (their home line is cli4) ask a lab with IPv4 only"
    on_linux, on_windows = m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb", platform="linux"), m.build_case(cell, fake_ports(), "ca.pem", "geoip.mmdb", platform="windows")
    assert {k: v for k, v in on_linux.items() if k != "udp_stun"} == on_windows, "the case differs only by the STUN servers the lab of Linux gives every cell"

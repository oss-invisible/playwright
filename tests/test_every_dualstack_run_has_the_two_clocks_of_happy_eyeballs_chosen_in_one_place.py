"""Happy Eyeballs of Firefox 159 has two clocks that let the speed of the machine decide which family wins: the 25 ms it waits for the preferred address and the 50 ms after which it starts the next attempt
(``third_party/rust/happy-eyeballs/src/lib.rs``:1180-1256, 1564-1572, 1955-2000). On a slow runner the lab's answers miss them and a cell is red for no fault of the browser: ``udp-443-socks5`` (run 51102177148, the AAAA
23 ms after the A) and ``held-aaaa-cli46`` (run 51112890183: retail's IPv4 attempt was still open when the AAAA arrived 70 ms after it began, so IPv6 started at once and won). Every run of the matrix, of ours and of
retail, is given both clocks long unless it keeps one and says why: the choice follows the road of that run (``_dualstack_matrix.clock_choice``)."""
import pytest

import _dualstack_latency as latency
import _dualstack_matrix as m
from _dualstack_heorder import HELD_AAAA, HTTPS_TYPE
from test_dualstack_matrix_verdict import fake_ports

pytestmark = pytest.mark.unit

CLOCKS = {m.RESOLUTION_DELAY_PREF, m.ATTEMPT_DELAY_PREF}


def every_run():
    for cell in m.cells_catalogue():
        yield cell.id, m.cell_clocks(cell)
        for ref in cell.references:
            yield ref.id, m.reference_clocks(ref)


def test_every_run_gives_each_clock_a_long_value_or_keeps_it_with_a_reason():
    for run, (prefs, kept) in every_run():
        assert set(prefs) | set(kept) == CLOCKS and not set(prefs) & set(kept), run
        assert all(value == m.CLOCK_MS for value in prefs.values()), run
        assert all(why in (m.KEPT_SYNC, m.KEPT_HELD, m.KEPT_NO_QUIC, m.KEPT_UNANSWERED, m.KEPT_TLS_HELD) for why in kept.values()), run


def test_the_cell_that_holds_the_aaaa_keeps_the_wait_for_the_preferred_address_and_has_the_delay_between_attempts_long():
    cell = m.cell_by_id("held-aaaa-cli46")
    prefs, kept = m.cell_clocks(cell)
    assert kept == {m.RESOLUTION_DELAY_PREF: m.KEPT_HELD} and prefs == {m.ATTEMPT_DELAY_PREF: m.CLOCK_MS}
    assert m.reference_clocks(cell.ref_family) == (prefs, kept), "retail is given what ours is given"


def test_behind_a_proxy_that_never_answers_a_connection_the_delay_between_attempts_is_the_one_of_firefox():
    """With a long delay the connection the double serves never starts, and the page of ``unanswered-socks5`` does not load (run 51125066474, job 157881321490)."""
    import _proxy_class_unanswered as double
    assert m.UNANSWERED_CLASSES == (double.ID,)
    cells = [cell for cell in m.cells_catalogue() if cell.road is not None and cell.road.klass == double.ID]
    assert cells and all(m.cell_clocks(cell)[1] == {m.ATTEMPT_DELAY_PREF: m.KEPT_UNANSWERED} for cell in cells)


def test_the_case_of_ours_and_of_retail_carries_the_clocks_into_the_prefs_the_browser_is_given():
    import _dualstack_cells as cells
    cell = m.cell_by_id("held-aaaa-cli46")
    for side, made in (("ours", m.build_case(cell, fake_ports(), "t.pem", "g.mmdb")), ("retail", m.build_reference_case(cell.ref_family, fake_ports(), "t.pem"))):
        assert made["clock_prefs"] == {m.ATTEMPT_DELAY_PREF: m.CLOCK_MS}
        assert cells.parse_case(made, side)["prefs"][m.ATTEMPT_DELAY_PREF] == m.CLOCK_MS


def test_a_network_whose_browser_waits_long_does_not_hold_the_https_answer(tmp_path):
    profile = tmp_path / "latency.json"
    for hold, waits_for in ((True, latency.ACCEPT), (False, None)):
        latency.write_network(profile, None, ["dual.test"], aaaa_first=True, hold_https=hold)
        assert latency.Profile(profile).release_of("dual.test", HTTPS_TYPE, False) == waits_for
    assert m.holds_https(m.cell_by_id("held-aaaa-cli46").ref_family) is True
    assert m.holds_https(m.cell_by_id("direct-cli46")) is False
    assert HELD_AAAA == m.cell_by_id("held-aaaa-cli46").held

"""Happy Eyeballs of Firefox 159 has two clocks that let the speed of the machine decide which family wins: the 25 ms it waits for the preferred address and the 50 ms after which it starts the next attempt
(``third_party/rust/happy-eyeballs/src/lib.rs``:1180-1256, 1564-1572, 1955-2000). On a slow runner the lab's answers miss them and a cell is red for no fault of the browser: ``udp-443-socks5`` (run 51102177148, the AAAA
23 ms after the A) and ``held-aaaa-cli46`` (run 51112890183: retail's IPv4 attempt was still open when the AAAA arrived 70 ms after it began, so IPv6 started at once and won). Every run of the matrix is given both clocks
long, ours and retail alike, unless it keeps one and says why (``_dualstack_matrix.clock_choice``)."""
import _dualstack_latency as latency
import _dualstack_matrix as m
from _dualstack_heorder import HELD_AAAA, HTTPS_TYPE
from test_dualstack_matrix_verdict import fake_ports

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
        assert all(why in (m.KEPT_SYNC, m.KEPT_HELD, m.KEPT_NO_QUIC) for why in kept.values()), run


def test_the_cell_that_holds_the_aaaa_keeps_the_wait_for_the_preferred_address_and_has_the_delay_between_attempts_long():
    cell = m.cell_by_id("held-aaaa-cli46")
    prefs, kept = m.cell_clocks(cell)
    assert kept == {m.RESOLUTION_DELAY_PREF: m.KEPT_HELD} and prefs == {m.ATTEMPT_DELAY_PREF: m.CLOCK_MS}
    assert m.reference_clocks(cell.ref_family) == (prefs, kept), "retail is given what ours is given"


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

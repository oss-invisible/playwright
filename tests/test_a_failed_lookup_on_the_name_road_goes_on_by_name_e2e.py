"""E2E: behind a SOCKS5 proxy whose road is not measured, a name whose lookup fails is still loaded, by name.

On the name road the CONNECT carries the name and the exit resolves it; the engine holds the connection for its own lookup only to give the page the DNS phase a user connected directly has. When that lookup FAILS the
connection must go on by name: the proxy is the one that knows the name. A connection that stayed held, or that failed with the lookup, would break a page that loads on every retail Firefox behind that proxy.

The stimulus: the FakeDoh has no address for the name (every answer is held ``DELAY_S``, the named delay of the lab), the lab proxy knows it (it resolves the zone at the loopback), so only the fallback can load it.
"""
from __future__ import annotations

import pytest

import _proxy_lab as lab_of
from _proxy_lab import Lab, ours_page, visit

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The delay every answer of the zone is held, a stimulus the FakeDoh makes (``delay_names``).
DELAY_MS = 60


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("lookup-fails"), DELAY_MS / 1000.0)
    yield made
    made.close()


def test_a_name_whose_lookup_fails_is_loaded_by_name_behind_a_socks5_proxy(lab, engine_at_least, engine_reaches, tmp_path):
    engine_at_least("firefox-74")
    made = []
    new_url = lab.new_url

    def unanswered_url(port=None):
        url = new_url(port)
        host = lab_of.host_of(url)
        for name in [n for n in lab.doh.names if n == host or n.endswith("." + host)]:
            del lab.doh.names[name]      # the lookup of the engine finds no address; the lab proxy still resolves the zone
        made.append(host)
        return url

    with ours_page(lab, "socks5", lab.trust_model(), tmp_path, exit_ip=None) as (evaluate, pause, proxy):      # no echo is answered: the road is not measured, the name road
        lab.new_url = unanswered_url
        try:
            fetch = visit(lab, evaluate, pause, proxy=proxy)
        finally:
            lab.new_url = new_url
        connects = [r for r in proxy.records if r.get("command") == "CONNECT" and r.get("port") == lab.site_port]

    assert lab.doh.queries_for(made[0]), "LAB FAILURE, no finding about ours: the engine never asked the DoH for %s, so no lookup failed" % made[0]
    assert "error" not in fetch, "a name whose lookup failed did not load behind a SOCKS5 proxy on the name road: %r (the proxy recorded: %r)" % (fetch, connects)
    assert connects and {r.get("atyp") for r in connects} == {lab_of.dsp.ATYP_NAME}, "the CONNECT to the site does not carry the name: %r" % connects
    if engine_reaches("firefox-78"):      # from firefox-78 the lookup, also a failed one, is inside the attempt of the connection: the page reads it as DNS time
        assert fetch["timing"]["dns"] >= DELAY_MS - 1, "the lookup that failed is not the DNS phase of the fetch: %r" % fetch["timing"]

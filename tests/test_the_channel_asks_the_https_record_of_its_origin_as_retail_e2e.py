"""E2E: when a page of an origin opens, our browser asks the HTTPS record of that origin under the same name, and with the same type, as retail Firefox 162 does.

What a site can read. The authoritative DNS of a site, or the DoH it resolves with, sees every question the browser asks. When a page of ``http://<name>:<port>/`` opens, the channel of the navigation
asks the HTTPS record (DNS type 65) of its origin under ``_<port>._https.<name>`` before it connects (netwerk/protocol/http/nsHttpChannel.cpp:1133-1152, the channel waits for the record, and
:8564-8574, the prefetch that asks it when ``canUseHTTPSRRonNetwork`` allows it, :1025-1066). A browser that did not ask it, or asked another type under that name, would be told apart from
retail by that question alone.

The arms. Both run in the network oracle's lab (``scripts/ci_ab_network.py``: its fake DoH, which answers the questions of the connectivity check as a real network does, its page server for
``page.lab.test``, its lab CA), one fresh lab and one fresh browser per run, because a browser caches the HTTPS record after its first lookup.

* ``retail``: retail Firefox 162 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), directly connected, no policies.json, driven by Marionette
  (``_retail_reference.RetailDriver``), started on a profile that already trusts the lab CA (``_dualstack_cells.prepare_trust_model``, made once, in the profile before the start, never imported after).
  The prefs it is given, and why:
  - ``_proxy_lab.RETAIL_PREFS`` (``network.proxy.type`` 0 so it is directly connected, and the first-run pages, the updater, telemetry, remote settings, OCSP and the other services of the browser off,
    so that nothing asks the machine's network for what the test does not make it ask), EXCEPT ``network.captive-portal-service.enabled`` and ``network.connectivity-service.enabled``;
  - those two are given the value of a retail user's Firefox, true (``_dualstack_cells.RETAIL_RESTORED_PREFS``; Marionette turns both off on the default branch, and a pref of the user branch
    shadows it), because the connectivity check decides whether a channel asks the HTTPS record of its origin;
  - ``network.trr.mode`` 3 and ``network.trr.uri`` / ``network.trr.bootstrapAddr`` named after the fake DoH of the lab: retail resolves by DoH to the fake DoH, as ours does behind the lab's gateway.
    Ours reaches the DoH at ``doh.gateway.test:443`` through the gateway (``_doh_servers.DOH_PROVIDER_PREFS``); retail has no gateway, so the same host name is given the port of the fake DoH and
    ``127.0.0.1`` as its bootstrap address (what ``_proxy_lab.Lab.provider_prefs`` gives retail), the same server and the same certificate of the lab CA;
  - ``network.trr.allow-rfc1918`` true, as ``oracle.lab_prefs()`` sets it, so that the loopback answers of the lab are accepted.
* ``ours``: the set under test, launched exactly as the oracle launches it (``oracle.launch``, behind the gateway of the lab, the lab CA in its profile), the page opened in a new context made with
  ``ignore_https_errors`` as ``oracle.walk_webrtc`` makes it. The script of the WebRTC page is not run.

The stimulus, in both arms: the top-level navigation to ``http://page.lab.test:<port of the page server>/rtc``, waited to its load.

The reading, per run: the sorted unique DNS types the fake DoH received for the name ``_<port>._https.page.lab.test`` between a mark taken before the navigation and the end of its load. The fake DoH
records a question before it sends the answer (``FakeDoh._answer``, tests/_doh_servers.py:439, the answer is sent after it, :494-499 and :519), and the channel asks the record before it connects, so the
question is in the list when the page has loaded and no wait is needed.

The control. In every retail run the reading is exactly ``[65]``. Otherwise ``_stock_twin.BrokenControl`` is raised with every retail run in the message: the lab or the reference is broken, and that says
nothing about ours.

The verdict. In every run of ours the reading equals the reading of retail, ``[65]``. The message of a failure lists every run of both arms. RUNS runs of each arm, alternating retail, ours, retail, ours.

Source of a declared difference. This test is the source of the entry ``the-channel-asks-the-https-record-of-its-origin-as-retail-asks-it`` of ci/ab-network-expected.json: the question the network
oracle sees from the published engine and from the candidate under that name is the question retail asks.
It measures the entry against retail: stock-test: tests/test_the_channel_asks_the_https_record_of_its_origin_as_retail_e2e.py::test_the_channel_asks_the_https_record_of_its_origin_as_retail_does

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail) and the jobs ``e2e-network`` and ``e2e-network-windows`` of
.github/workflows/e2e.yml, after the network oracle, with the retail build they fetch. The two other tests of the row that need the oracle's lab (the CONNECTs to a proxy that asks for credentials and the DoH questions of a visit) do not run
there: they run in the jobs ``e2e-network-cells`` and ``e2e-network-cells-windows``, one part each.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Tuple

import pytest

import _dualstack_cells as cells
import _retail_reference as retail
from _doh_servers import DOH_HOST, DOH_PATH
from _proxy_lab import RETAIL_PREFS
from _stock_twin import BrokenControl

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ci_ab_network as oracle  # noqa: E402

#: Runs of each arm, alternating retail, ours.
RUNS = 3
#: What retail asks under the name of the origin: the HTTPS record, DNS type 65.
EXPECTED = [65]
#: The guard against a launch that hangs (three launches of retail, three of ours, the two trust models), never a verdict.
GUARD_S = 900


def _url(lab) -> str:
    return "http://%s:%d/rtc" % (oracle.PAGE_NAME, lab.site.port)


def _asked(lab, mark: int) -> List[int]:
    """The sorted unique types the fake DoH of ``lab`` received for the HTTPS-record name of the page's origin since ``mark`` questions."""
    name = "_%d._https.%s" % (lab.site.port, oracle.PAGE_NAME)
    return sorted({q.qtype for q in list(lab.doh.queries[mark:]) if q.name == name})


def _retail_prefs(lab) -> dict:
    prefs = {k: v for k, v in RETAIL_PREFS.items() if k not in cells.RETAIL_RESTORED_PREFS}
    prefs.update(cells.RETAIL_RESTORED_PREFS)
    prefs.update({"network.trr.mode": 3, "network.trr.uri": "https://%s:%d%s" % (DOH_HOST, lab.doh.port, DOH_PATH),
                  "network.trr.bootstrapAddr": "127.0.0.1", "network.trr.allow-rfc1918": True})
    return prefs


def _retail_run(executable: str, model: Path, lab) -> List[int]:
    with cells.CellRetailSession(executable, _retail_prefs(lab), {}, trust_model=model, marionette_recommended=True) as session:
        driver = retail.RetailDriver(session)
        mark = len(lab.doh.queries)
        driver.goto(_url(lab))
        return _asked(lab, mark)


def _ours_run(binary: str, seed: int, lab, patch, name: str) -> List[int]:
    oracle.begin_launch(seed, name)
    session = oracle.launch(binary, seed, lab, patch)
    with session as browser:
        context = browser.new_context(ignore_https_errors=True)
        try:
            page = context.new_page()
            mark = len(lab.doh.queries)
            page.goto(_url(lab), wait_until="load", timeout=60000)
            reading = _asked(lab, mark)
        finally:
            context.close()
        # Glean is born when a window opens; a close before it has initialised can end the parent with -11 (the oracle waits for it in every launch). It is read from the host, after the reading.
        late = oracle.glean_ready(session, seed, name)
        assert not late, "the launch %s: %s" % (name, late)
    return reading


@pytest.mark.timeout(GUARD_S, method="thread")
def test_the_channel_asks_the_https_record_of_its_origin_as_retail_does(firefox_binary, tmp_path, monkeypatch):
    executable = retail.retail_executable()
    seed = oracle.default_seeds()[0]
    model = cells.prepare_trust_model(executable, str(oracle.lab_trust().ca.ca_pem), tmp_path / "retail-trust-model")
    runs: List[Tuple[str, int, List[int]]] = []
    for i in range(1, RUNS + 1):
        with oracle.open_lab() as lab:
            runs.append(("retail", i, _retail_run(executable, model, lab)))
        print("retail run %d: types asked for the HTTPS record name of the origin: %s" % (i, runs[-1][2]))
        with oracle.open_lab() as lab:
            runs.append(("ours", i, _ours_run(firefox_binary, seed, lab, monkeypatch, "channel-https-%d" % i)))
        print("ours run %d: types asked for the HTTPS record name of the origin: %s" % (i, runs[-1][2]))
    listing = "; ".join("%s %d: %s" % run for run in runs)
    if any(reading != EXPECTED for arm, _i, reading in runs if arm == "retail"):
        raise BrokenControl("retail Firefox 162 did not ask exactly %s under _<port>._https.%s in every run, so the lab or the reference is broken and this says nothing about ours. Runs: %s"
                            % (EXPECTED, oracle.PAGE_NAME, listing))
    assert all(reading == EXPECTED for arm, _i, reading in runs if arm == "ours"), (
        "ours asks another question than retail under _<port>._https.%s when a page of its origin opens (retail asks %s in every run). Runs: %s" % (oracle.PAGE_NAME, EXPECTED, listing))

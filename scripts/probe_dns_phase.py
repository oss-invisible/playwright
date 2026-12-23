"""Study probe (never merged): the DNS phase a page reads for connections that wait for a slow lookup, retail Firefox 159 and ours, directly connected and behind a SOCKS5 proxy
that is given addresses (the browser resolves by itself), with Happy Eyeballs pinned off and on on both sides. One fresh browser for each visit."""
from __future__ import annotations

import collections
import contextlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import _dualstack_cells as cells
import _proxy_lab as lab_of
import test_a_request_waits_for_the_lookup_of_its_name_only_when_it_opens_a_connection_e2e as case
from _proxy_lab import Lab, ours_page, retail_page
from _session_end import EndingPlaywright

HE_PREF = "network.http.happy_eyeballs_enabled"
ARMS = ("retail-direct", "retail-socks", "ours-direct", "ours-socks")


@contextlib.contextmanager
def arm_page(lab, arm, he, model, directory):
    if arm == "retail-direct":
        with retail_page(lab, prefs={HE_PREF: he}) as (evaluate, pause):
            yield evaluate, pause
    elif arm == "retail-socks":
        proxy = lab_of._start_proxy(lab, "socks5", "stock-socks5")
        try:
            prefs = cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": proxy.port})
            # version 5 reads socks5_remote_dns, version 4 socks_remote_dns: both off, the browser resolves and the proxy gets addresses
            prefs.update({"network.proxy.socks5_remote_dns": False, "network.proxy.socks_remote_dns": False, HE_PREF: he})
            with retail_page(lab, prefs=prefs) as (evaluate, pause):
                yield evaluate, pause
        finally:
            proxy.stop()
    elif arm == "ours-socks":
        with ours_page(lab, "socks5", model, directory, extra_prefs={HE_PREF: he}) as (evaluate, pause, _proxy):
            yield evaluate, pause
    else:
        profile = cells.copy_trust_model(model, lab_of.ours_profile(directory, "direct"))
        session = EndingPlaywright(42, headless=True, proxy=None, humanize=False, show_cursor=False, timezone="America/New_York", locale="en-US",
                                   extra_prefs=lab.provider_prefs({"network.trr.mode": 3, HE_PREF: he}), binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
        with session as launched:
            session._patch_new_context_defaults(launched.browser)
            page = launched.browser.new_page(ignore_https_errors=True)
            page.goto(lab.page_url(), wait_until="load", timeout=45000)
            yield (lambda expression: page.evaluate("() => (%s)" % expression)), (lambda: page.wait_for_timeout(50))


def main(out: Path, reps: int) -> None:
    root = Path(tempfile.mkdtemp())
    (root / "lab").mkdir()
    lab = Lab(root / "lab", case.DELAY_S)
    lab.closing_hold_s = case.HOLD_S
    model = lab.trust_model()
    try:
        with open(out, "w") as sink:
            for rep in range(reps):
                for he in (False, True):
                    for arm in ARMS:
                        proxied, asked = len(lab.proxy_log), len(lab.doh_records())
                        row = {"rep": rep, "he": he, "arm": arm}
                        directory = Path(tempfile.mkdtemp(dir=root))
                        try:
                            with arm_page(lab, arm, he, model, directory) as (evaluate, pause):
                                row["r"] = case._together(lab, evaluate, pause)
                        except BaseException as error:  # a probe records every failure and goes on
                            if isinstance(error, KeyboardInterrupt):
                                raise
                            row["error"] = "%s: %s" % (type(error).__name__, str(error)[:600])
                        row["proxy"] = dict(collections.Counter("%s atyp=%s" % (r.get("command"), r.get("atyp")) for r in lab.proxy_log[proxied:]))
                        row["doh"] = len(lab.doh_records()) - asked
                        sink.write(json.dumps(row) + "\n")
                        sink.flush()
                        r = row.get("r", [])
                        print(rep, "he=%d" % he, arm, "looked=%d waiting=%d" % (len(case._looked_up(r)), len(case._waiting(r))), "doh=%d" % row["doh"], row["proxy"], row.get("error", ""), flush=True)
    finally:
        lab.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]))

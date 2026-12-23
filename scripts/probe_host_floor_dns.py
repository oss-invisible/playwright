"""Study probe (branch probe/host-floor-aaaa, never merged): when the A and AAAA questions of a navigation reach the DNS of the lab, next to when the load returns.

It drives the pieces of the host_floor test unchanged (its DNS server, its web server, its retail session) and only records the time of every question.
"""
from __future__ import annotations

import os
import statistics
import sys
import tempfile
import threading
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))

import test_a_windows_host_without_native_https_records_connects_as_retail_e2e as t  # noqa: E402

LAUNCHES = int(os.environ.get("PROBE_LAUNCHES", "8"))
NAMES_PER_LAUNCH = 4
CONNECTIVITY = "network.connectivity-service.enabled"


class Timed(list):
    """The ``asked`` list of the lab DNS, with the time of every question."""

    def __init__(self):
        super().__init__()
        self.times = []
        self.cond = threading.Condition()

    def append(self, item):
        with self.cond:
            self.times.append((time.perf_counter(), item))
            super().append(item)
            self.cond.notify_all()

    def first(self, host, qtype):
        return next((when for when, (name, kind) in self.times if name == host and kind == qtype), None)


def visit(who, launch, index, dns, asked, goto, evaluate, rows):
    host = "%s-%d-%d-%s%s" % (who, launch, index, uuid.uuid4().hex[:6], t.SUFFIX)
    with t.FirstBytes() as server:
        try:
            start = time.perf_counter()
            page = t.visit(goto, evaluate, "http://%s:%d/page" % (host, server.server_address[1]))
            loaded = time.perf_counter()
            at_load = sorted(dns.types_asked_for(host))
            with asked.cond:
                asked.cond.wait_for(lambda: asked.first(host, 28) is not None, timeout=10)
        finally:
            server.shutdown()

    def ms(when):
        return None if when is None else round((when - start) * 1000, 1)

    row = {"launch": launch, "name": index, "load": ms(loaded), "A": ms(asked.first(host, 1)), "AAAA": ms(asked.first(host, 28)), "at_load": at_load,
           "later": sorted(dns.types_asked_for(host)), "ok": not isinstance(page, str)}
    rows.append(row)
    print(who, row, flush=True)


def main():
    from invisible_playwright import InvisiblePlaywright

    executable = t.retail.retail_executable()
    base = {name: value for name, value in t.RETAIL_PREFS.items() if name != "dom.security.https_first"}
    results = {}
    with t.lab_resolver() as dns:
        asked = dns.asked = Timed()
        for who in ("retail-as-test", "ours", "ours-happy-eyeballs-off"):
            rows = results[who] = []
            log = os.path.join(tempfile.mkdtemp(), "moz")
            # the lab has no proxy and no credential: these modules print only its own names
            os.environ["MOZ_LOG"] = "timestamp,sync,nsHttp:5,nsHostResolver:5,nsSocketTransport:5"
            os.environ["MOZ_LOG_FILE"] = log
            try:
                if who.startswith("retail"):
                    with t.cells.CellRetailSession(executable, base, {}, marionette_recommended=True) as session:
                        driver = t.retail.RetailDriver(session)
                        for index in range(NAMES_PER_LAUNCH):
                            visit(who, 0, index, dns, asked, driver.goto, driver.eval, rows)
                else:
                    extra = {"network.http.happy_eyeballs_enabled": False} if who.endswith("off") else {}
                    with InvisiblePlaywright(seed=t.SEED, binary_path=os.environ["INVPW_BINARY_PATH"], headless=True, extra_prefs=extra) as browser:
                        page = browser.new_context().new_page()
                        for index in range(NAMES_PER_LAUNCH):
                            visit(who, 0, index, dns, asked, page.goto, page.evaluate, rows)
            finally:
                os.environ.pop("MOZ_LOG", None)
                os.environ.pop("MOZ_LOG_FILE", None)
            print_log(who, os.path.dirname(log))

    print("\nSUMMARY side | visits | AAAA missing at load | AAAA never (10 s) | first visit of a launch missing at load | median ms load / A / AAAA")
    for who, rows in results.items():
        def median(key):
            values = [row[key] for row in rows if row[key] is not None]
            return round(statistics.median(values), 1) if values else None

        print(who, "|", len(rows), "|", sum(28 not in row["at_load"] for row in rows), "|", sum(row["AAAA"] is None for row in rows), "|",
              sum(28 not in row["at_load"] for row in rows if row["name"] == 0), "|", median("load"), median("A"), median("AAAA"))


def print_log(who, directory):
    shown = 0
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        print("FILE", who, name, os.path.getsize(path), flush=True)
        if "child" in name:
            continue
        with open(path, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                keep = ("%s-0-0-" % who in line or "dnsFlags=" in line or "ipPref" in line or "CreateHappyEyeballs" in line or "Prefetch" in line)
                if keep and shown < 220:
                    print("LOG", who, line.rstrip()[:250])
                    shown += 1


if __name__ == "__main__":
    main()

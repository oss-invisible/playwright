"""Hunt (not a test): the arm "retail, record" of the two https_record tests, again and again. It decides nothing."""
import glob
import os
import shutil
import sys
import time
from pathlib import Path

import _dualstack_cells as cells
import _proxy_lab as lab_of
import _retail_reference as retail  # noqa: F401
import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_dns import encode_https

ROUNDS = int(os.environ.get("RR_ROUNDS", "60"))
work, out = Path(sys.argv[1]), Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)
out.mkdir(parents=True, exist_ok=True)
lab = lab_of.Lab(work, site_alpn=["http/1.1"])
failed = 0
try:
    prefs = dict(lab_of.RETAIL_PREFS, **{"network.trr.mode": 3}, **lab.provider_prefs())
    prefs.update(shared.RETAIL_USER_PREFS)
    for number in range(ROUNDS):
        name = shared.new_name(lab)
        lab.doh.records[(shared.https_question(lab.page_port, name), QTYPE_HTTPS)] = encode_https("1 . alpn=http/1.1 port=%d" % lab.site_port)
        logs = work / ("moz-%d" % number)
        logs.mkdir()
        environment = {"MOZ_LOG": "timestamp,sync,nsHttp:5,nsHostResolver:5", "MOZ_LOG_FILE": str(logs / "log")}
        requests_mark, errors_mark, started = len(lab.requests), len(lab.tls_errors), time.perf_counter()
        reading = None
        try:
            with cells.CellRetailSession(retail.retail_executable(), prefs, {}, trust_model=lab.trust_model(), marionette_recommended=True, environment=environment) as session:
                driver = retail.RetailDriver(session)
                driver.goto("http://%s:%d/" % (name, lab.page_port))
                reading = driver.eval("location.protocol")
        except Exception as exc:  # noqa: BLE001 - the reading of a failed navigation is its message
            reading = "error: %s" % str(exc).splitlines()[0][:200]
        served = [(r["scheme"], r["port"]) for r in lab.requests[requests_mark:] if r["path"] == "/"]
        if reading == "https:" and served == [("https", lab.site_port)]:
            shutil.rmtree(logs, ignore_errors=True)
            continue
        failed += 1
        print("FAILED round %d: %s served %s page_port %d site_port %d" % (number, reading, served, lab.page_port, lab.site_port))
        print("  tls errors: %s" % (lab.tls_errors[errors_mark:] or "none"))
        for asked, qtype, at in list(lab.doh.arrivals):
            if name in asked:
                print("  %8.1f ms DoH asked %s type %s" % ((at - started) * 1000, asked, qtype))
        for asked, qtype, outcome, at in list(lab.doh.sent):
            if name in asked:
                print("  %8.1f ms DoH answered %s type %s: %s" % ((at - started) * 1000, asked, qtype, outcome))
        shutil.copytree(logs, out / ("moz-%d" % number), dirs_exist_ok=True)
        shutil.rmtree(logs, ignore_errors=True)
finally:
    lab.close()
print("HUNT rounds %d failed %d" % (ROUNDS, failed))

"""The control leg of P2 behind the socks5 double, over and over until a load hangs or the time of the job's loop is spent."""
import importlib
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

e2e = importlib.import_module("test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e")

SPEND_S = int(os.environ["SPEND_S"])
lab = e2e.Lab(pathlib.Path(tempfile.mkdtemp(prefix="p2-hunt-")))
may_lose = e2e.profile_p2.declared_may_lose()
origin_a, origin_o, stop = e2e.sites.start((0, 0), "127.0.0.1", e2e._site_names(lab))
e2e._declare_https_records(lab, [origin_a, origin_o])
sync_playwright = e2e._stock_client()


def drive(browser):
    return e2e.profile_p2.drive(browser, origin_a, e2e.HARD, e2e.REPETITIONS, may_lose=may_lose, state=stop.state)


began, legs, loads, hung = time.monotonic(), 0, 0, []
try:
    while not hung and time.monotonic() - began < SPEND_S:
        proxy = e2e.lab_of._start_proxy(lab, "socks5", "hunt-%d" % legs, e2e.dsp.UDP_NONE, names_only=False)
        proxy.number_records()
        e2e._route_doh(lab, proxy)
        try:
            cells = e2e._control(sync_playwright, proxy, "socks5", drive)
        finally:
            proxy.stop()
        legs += 1
        loads += len(cells)
        hung = [c for c in cells if c.get("hung")]
finally:
    stop()
    lab.close()
for cell in hung:
    print("HUNG %s round %s\n%s" % (cell["pattern"], cell["round"], cell["hung"]), flush=True)
print("legs: %d, loads: %d, hung: %d" % (legs, loads, len(hung)))
sys.exit(1 if hung else 0)

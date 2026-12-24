"""Diagnostic only (never merged): one goto, many times, to a port nobody listens on; what the client heard of each navigation."""
import asyncio, collections, json, os, pathlib, socket, sys, time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tests"))

from invisible_core.juggler import connection, lifecycle  # noqa: E402
from invisible_puppeteer import errors, launch  # noqa: E402
from _evidence_on_failure import FailureEvidence  # noqa: E402

EVENTS = []
T0 = time.perf_counter()
KEYS = ("frameId", "navigationId", "errorText", "url", "name", "errorCode", "requestId", "isIntercepted", "redirectedFrom")


def note(what, data):
    EVENTS.append([round((time.perf_counter() - T0) * 1000, 2), what, data])


_on_event = lifecycle.Lifecycle._on_event
_send_placed = connection.Connection.send_placed


def on_event(self, method, p):
    note(method, {k: p[k] for k in KEYS if k in p})
    return _on_event(self, method, p)


def send_placed(self, method, *args, **kwargs):
    note("send " + method, {})
    out = _send_placed(self, method, *args, **kwargs)
    note("reply " + method, {"result": out[0], "after": out[1], "delivered": self.delivered})
    return out


lifecycle.Lifecycle._on_event = on_event
connection.Connection.send_placed = send_placed


def listening(host):
    try:
        with socket.create_connection((host, 9000), timeout=1):
            return "LISTENING"
    except OSError as e:
        return type(e).__name__


def chain(e):
    out = []
    while e is not None and len(out) < 6:
        out.append("%s: %s" % (type(e).__name__, str(e)[:300]))
        e = e.__cause__ or e.__context__
    return out


async def phase(name, rounds, out):
    options = {"args": ["--no-sandbox"]}
    if os.environ.get("INVPW_BINARY_PATH"):
        options["executablePath"] = os.environ["INVPW_BINARY_PATH"]
    with FailureEvidence("goto-refused-" + name) as evidence:
        if name == "traced":
            evidence.arm()
        browser = await launch(options)
        count, orders, kept = collections.Counter(), collections.Counter(), 0
        try:
            for i in range(rounds):
                context = await browser.createIncognitoBrowserContext()
                page = await context.newPage()
                del EVENTS[:]
                note("round", {"i": i})
                state = None
                try:
                    await page.goto("http://localhost:9000/test/1.html", {"timeout": 5000})
                    result = "OK"
                except errors.TimeoutError as e:
                    result, why = "TIMEOUT", chain(e)
                    life = page._engine.lifecycle
                    f = life.frame(page._engine.main_frame_id)
                    state = {"navigation": f.navigation, "aborted": f.aborted, "commits": f._commits, "started": f._started,
                             "states": sorted(f.states), "url": f.url, "why": why}
                except Exception as e:
                    result = "%s: %s" % (type(e).__name__, str(e).split(" at ")[0][:120])
                count[result] += 1
                seen = [w.split(".")[-1] for _, w, _d in EVENTS if w.startswith("Page.navigation") or w == "reply Page.navigate" or w == "Page.eventFired"]
                orders[result[:7] + " " + ">".join(seen)] += 1
                if result == "TIMEOUT":
                    print("TIMEOUT round", i, json.dumps(state, default=str), flush=True)
                if result == "TIMEOUT" or not result.startswith("PageError"):
                    if kept < 5:
                        kept += 1
                        await asyncio.sleep(1)
                        record = {"round": i, "result": result, "state": state, "events": list(EVENTS)}
                        (out / ("%s-round-%d.json" % (name, i))).write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
                        evidence.keep("round %d %s" % (i, result))
                if i < 2:
                    (out / ("%s-sample-%d.json" % (name, i))).write_text(json.dumps([result, EVENTS], indent=1, default=str), encoding="utf-8")
                await context.close()
                if (i + 1) % 50 == 0:
                    print("PROGRESS", name, i + 1, dict(count), flush=True)
        finally:
            await browser.close()
    for result, n in count.most_common():
        print("RESULT", name, "count", n, "of", rounds, result, flush=True)
    for order, n in orders.most_common(8):
        print("RESULT", name, "order", n, order, flush=True)


async def main():
    out = pathlib.Path(os.environ["RUNNER_TEMP"]) / "invpw-evidence"
    out.mkdir(parents=True, exist_ok=True)
    print("port 9000:", "127.0.0.1", listening("127.0.0.1"), "::1", listening("::1"))
    await phase("plain", 300, out)
    await phase("traced", 150, out)


asyncio.run(main())

"""Temporary probe (never merged): how long an iframe of another site takes to load. One page of our own, loaded again and again, one load per
arm in turn, on the same runner: retail; ours as the bank drives it (Juggler and the core's preferences); the core's preferences with no Juggler
actors; Juggler with no preferences of the core; neither."""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import queue
import re
import shutil
import struct
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path

import run  # first: it puts tests/ and this folder on the path
import collect

TARGET = "/_invpw/iframe-load.https.window.html"
PAGE = """// META: script=/common/get-host-info.sub.js
promise_test(async () => {
  const origin = get_host_info().HTTPS_NOTSAMESITE_ORIGIN;
  const frames = [];
  for (let i = 0; i < 6; i++) {
    const frame = document.createElement("iframe");
    const started = performance.now();
    await new Promise(done => { frame.onload = done; frame.src = origin + "/common/blank.html?" + i + "-" + Math.random(); document.body.appendChild(frame); });
    frames.push(Math.round((performance.now() - started) * 10) / 10);
    frame.remove();
  }
  const nav = performance.getEntriesByType("navigation")[0];
  const parent = {};
  for (const name of ["fetchStart", "requestStart", "responseStart", "domComplete", "loadEventEnd"]) { parent[name] = Math.round(nav[name]); }
  throw new Error("READING" + JSON.stringify({ frames: frames, parent: parent }));
}, "iframe of another site");
"""
CALL = b"ActorManagerParent.addJSWindowActors("
NOTHING = b"void" + b" " * (len(CALL) - 5) + b"("
ACTOR_JS = """
const [resolve] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
try { win.gBrowser.selectedBrowser.browsingContext.currentWindowGlobal.getActor("JugglerFrame"); resolve("registered"); }
catch (e) { resolve("absent " + e.name); }
"""


OBSERVERS = rb"new NetworkObserver\([^;]*\);"


def unregister(omni: Path, observers: bool = False) -> None:
    """Rewrites juggler/components/Juggler.js inside omni.ja in place: the call that registers the actors becomes `void (...)`; with `observers`,
    the NetworkObserver is not built instead (same length, so the archive keeps its offsets)."""
    data = bytearray(omni.read_bytes())
    at, found = 0, []
    while True:
        at = data.find(b"PK\x01\x02", at)
        if at < 0:
            break
        method, = struct.unpack_from("<H", data, at + 10)
        csize, = struct.unpack_from("<I", data, at + 20)
        nlen, = struct.unpack_from("<H", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        if bytes(data[at + 46:at + 46 + nlen]).endswith(b"juggler/components/Juggler.js"):
            found.append((at, local, method, csize))
        at += 4
    if len(found) != 1:
        raise RuntimeError(f"{omni} holds {len(found)} Juggler.js")
    at, local, method, csize = found[0]
    lnlen, lextra = struct.unpack_from("<HH", data, local + 26)
    start = local + 30 + lnlen + lextra
    raw = bytes(data[start:start + csize])
    text = zlib.decompress(raw, -15) if method == 8 else raw
    if observers:
        text, times = re.subn(OBSERVERS, lambda call: b"void 0;".ljust(len(call.group(0))), text)
    else:
        times = text.count(CALL)
        text = text.replace(CALL, NOTHING)
    if times != 1:
        raise RuntimeError(f"the call is in Juggler.js {times} times")
    if method == 8:
        pack = zlib.compressobj(9, zlib.DEFLATED, -15)
        out = pack.compress(text) + pack.flush()
    else:
        out = text
    if len(out) > csize:
        raise RuntimeError(f"the new entry is {len(out)} bytes, the old one {csize}")
    data[start:start + len(out)] = out
    for head in (local + 14, at + 16):
        struct.pack_into("<III", data, head, zlib.crc32(text), len(out), len(text))
    omni.write_bytes(bytes(data))


def load(go, reports: Path) -> dict:
    report = reports / (collect.key_of(run.address(TARGET)) + ".json")
    report.unlink(missing_ok=True)
    started = time.monotonic()
    go(run.address(TARGET))
    while time.monotonic() < started + 40 and not report.exists():
        time.sleep(0.02)
    seconds = round(time.monotonic() - started, 2)
    if not report.exists():
        return {"seconds": seconds, "reading": None}
    time.sleep(0.02)
    said = json.loads(report.read_text(encoding="utf-8"))["tests"]
    found = re.search(r"READING(\{.*\})", said[0][2] if said else "")
    return {"seconds": seconds, "reading": json.loads(found.group(1)) if found else None, "said": "" if found else str(said)[:300]}


class WithPrefs(run.Retail):
    """Driven as retail is (Marionette), with preferences of our own under the ones of the retail profile."""

    def __init__(self, executable: str, dpr: float, trust_model: Path, under: dict) -> None:
        super().__init__(executable, dpr, trust_model)
        self.under = under

    def __enter__(self):
        usual = run.retail.PROFILE_PREFS
        run.retail.PROFILE_PREFS = {**self.under, **usual}
        try:
            return super().__enter__()
        finally:
            run.retail.PROFILE_PREFS = usual


def core_prefs(work: Path) -> dict:
    """What the core writes into the profile of a launch of ours with the seed of the bank."""
    from invisible_playwright import InvisiblePlaywright

    profile = work / "core-prefs"
    profile.mkdir()
    with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, profile_dir=profile, timezone=run.ZONE, locale=run.LANGUAGE):
        pass
    found = {}
    for line in (profile / "user.js").read_text(encoding="utf-8").splitlines():
        if line.startswith("user_pref(") and line.endswith(");"):
            name, value = json.loads("[" + line[len("user_pref("):-2] + "]")
            found[name] = value
    return found


@contextlib.contextmanager
def juggler_only(binary: Path, trust_model: Path, dpr: float, work: Path):
    """Our browser driven by Juggler with none of the core's preferences."""
    from invisible_playwright._pw.sync_api import sync_playwright

    profile = Path(tempfile.mkdtemp(prefix="juggler-", dir=work))
    run.cells.copy_trust_model(trust_model, profile)
    with run.OwnDisplay() as display, sync_playwright() as driver:
        context = driver.firefox.launch_persistent_context(user_data_dir=str(profile), executable_path=str(binary), headless=False,
                                                           firefox_user_prefs={"layout.css.devPixelsPerPx": str(dpr)},
                                                           env=display.environ(dict(os.environ)))
        try:
            open_page = context.pages[0] if context.pages else context.new_page()

            def go(url):
                nonlocal open_page
                context.clear_cookies()
                page = context.new_page()
                open_page.close()
                open_page = page
                page.goto(url, wait_until="commit", timeout=30000)

            yield go
        finally:
            context.close()


class Own:
    """A thread of its own for one sync Playwright: a second one cannot start on a thread that has one."""

    def __init__(self):
        self.asked, self.said = queue.Queue(), queue.Queue()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            call = self.asked.get()
            if call is None:
                return
            try:
                self.said.put((call(), None))
            except BaseException as error:  # noqa: BLE001 - handed to the caller
                self.said.put((None, error))

    def __call__(self, call):
        self.asked.put(call)
        out, error = self.said.get()
        if error is not None:
            raise error
        return out

    def stop(self):
        self.asked.put(None)


@contextlib.contextmanager
def apart(manager):
    """The context manager entered, used and left on a thread of its own."""
    own = Own()
    try:
        go = own(manager.__enter__)
        try:
            yield lambda url: own(lambda: go(url))
        finally:
            own(lambda: manager.__exit__(None, None, None))
    finally:
        own.stop()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--engine-name", required=True)
    parser.add_argument("--job", required=True, type=int)
    parser.add_argument("--minutes", type=float, default=20)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    os.environ["INVPW_HUNT_REPORTS"] = str(reports)
    trust_model = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    binary = args.binary.resolve()
    shutil.copytree(binary.parent, work / "noactors", symlinks=True)
    unregister(work / "noactors" / "omni.ja")
    noactors = str(work / "noactors" / binary.name)
    shutil.copytree(binary.parent, work / "nonet", symlinks=True)
    unregister(work / "nonet" / "omni.ja", observers=True)
    nonet = work / "nonet" / binary.name
    retail = run.retail.retail_executable()
    under = core_prefs(work)
    print(f"core preferences: {len(under)}", flush=True)
    counts: dict = {}
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"), open(args.out / "hunt.jsonl", "w", encoding="utf-8") as results:
        (args.wpt.resolve() / "_invpw" / "iframe-load.https.window.js").write_text(PAGE, encoding="utf-8")
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        # one block: the three arms open at the same time and take one load each in turn, so a slow spell of the runner falls on all
        deadline = time.monotonic() + args.minutes * 60
        block = 0
        while time.monotonic() < deadline:
            try:
                with contextlib.ExitStack() as stack:
                    def up(name, manager, block=block):
                        try:
                            session = stack.enter_context(manager)
                        except Exception as failure:  # noqa: BLE001  the other arms go on
                            said = f"{type(failure).__name__}: {str(failure)[:3000]}"
                            print(f"block {block} {name} did not start: {said}", flush=True)
                            results.write(json.dumps({"side": "block", "arm": name, "died": said}) + "\n")
                            return None
                        print(f"block {block} {name}: up", flush=True)
                        return session

                    theirs = up("retail", run.Retail(retail, dpr, trust_model))
                    bare = up("neither", run.Retail(noactors, dpr, trust_model))
                    prefs_only = up("prefs", WithPrefs(noactors, dpr, trust_model, under))
                    for name, session in (("retail", theirs), ("neither", bare), ("prefs", prefs_only)):
                        if session is not None:
                            actor = session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": ACTOR_JS, "args": []})["value"]
                            print(f"block {block} {name}: JugglerFrame {actor}", flush=True)
                    mine = up("both", run.ours(trust_model, dpr))
                    plain = up("juggler", apart(juggler_only(binary, trust_model, dpr, work)))
                    unwatched = up("jnonet", apart(juggler_only(nonet, trust_model, dpr, work)))
                    arms = [(name, go) for name, go in (("retail", theirs and theirs.go), ("both", mine), ("prefs", prefs_only and prefs_only.go),
                                                        ("juggler", plain), ("jnonet", unwatched), ("neither", bare and bare.go)) if go]
                    end = min(deadline, time.monotonic() + 300)
                    turn = 0
                    while arms and time.monotonic() < end:
                        for step in range(len(arms)):
                            name, go = arms[(turn + step) % len(arms)]
                            line = {"side": name, "engine": args.engine_name, "block": block, **load(go, reports)}
                            counts.setdefault(name, []).append(line["reading"])
                            results.write(json.dumps(line) + "\n")
                        results.flush()
                        turn += 1
            except Exception as failure:  # noqa: BLE001  a block that dies is a reading, the hunt goes on
                print(f"block {block} died: {type(failure).__name__}: {str(failure)[:800]}", flush=True)
                results.write(json.dumps({"side": "block", "died": f"{type(failure).__name__}: {str(failure)[:800]}"}) + "\n")
            block += 1
    for name, got in counts.items():
        read = [r for r in got if r]
        warm = sorted(f for r in read for f in r["frames"][1:])
        first = sorted(r["frames"][0] for r in read)
        print(f"{name}: {len(got)} loads, {len(read)} readings, iframe median ms first {first[len(first) // 2] if first else None},"
              f" later {warm[len(warm) // 2] if warm else None}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

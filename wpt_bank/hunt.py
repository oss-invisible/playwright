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
import zipfile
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
PROBE = "try{ChromeUtils.importESModule('resource://gre/modules/juggler/Trace.js').trace('probe',%s,%s);}catch(e){}"


def said(what: str, detail: str) -> str:
    return PROBE % (what, detail)


def timed_method(text: str, name: str, params: str, what: str, detail: str) -> str:
    """The method `name` renamed, and one of the same name in front of it that says how long it took."""
    head = f"\n  {name}({params}) {{"
    if text.count(head) != 1:
        raise RuntimeError(f"{name} is there {text.count(head)} times")
    wrap = (f"\n  {name}({params}) {{\n    const t = ChromeUtils.now();\n    try {{ return this.{name}__({params}); }}\n"
            f"    finally {{ {said(what, detail)} }}\n  }}\n")
    return text.replace(head, wrap + f"\n  {name}__({params}) {{")


def instrument(name: str, text: str, preload: bool, timed: bool = True) -> str:
    if not timed and not name.endswith("juggler/components/Juggler.js"):
        return text
    if name.endswith("juggler/JugglerFrameChild.sys.mjs"):
        text = timed_method(text, "handleEvent", "aEvent", "'event'",
                            "{ms: ChromeUtils.now() - t, type: aEvent.type, url: this.document?.documentURI, bc: this.browsingContext?.id}")
        text = timed_method(text, "actorCreated", "", "'actorCreated'", "{ms: ChromeUtils.now() - t}")
        head = '"use strict";'
        text = text.replace(head, head + "\nconst __m0 = ChromeUtils.now();", 1)
        text += "\n" + said("'module'", "{ms: ChromeUtils.now() - __m0}") + "\n"
    elif name.endswith("juggler/SimpleChannel.js"):
        now = "(typeof ChromeUtils === 'undefined' ? 0 : ChromeUtils.now())"
        for head, extra in (("\n  bindToActor(actor) {", f"\n    this.__bound = {now};"),
                            ("\n  _markAsReady() {", "\n    if (this.__bound) { const t = this.__bound; this.__bound = 0; "
                             + said("'ready'", "{ms: ChromeUtils.now() - t, type: 'proc' + Services.appinfo.processType}") + " }")):
            if text.count(head) != 1:
                raise RuntimeError(head)
            text = text.replace(head, head + extra)
    elif name.endswith("juggler/content/main.js"):
        head = "export function initialize(browsingContext, docShell) {"
        if text.count(head) != 1:
            raise RuntimeError("initialize")
        wrap = ("export function initialize(browsingContext, docShell) {\n  const t = ChromeUtils.now();\n"
                "  try { return initialize__(browsingContext, docShell); }\n  finally { "
                + said("'initialize'", "{ms: ChromeUtils.now() - t, bc: browsingContext.id}") + " }\n}\n")
        text = text.replace(head, wrap + "function initialize__(browsingContext, docShell) {")
    elif name.endswith("juggler/NetworkObserver.js"):
        text = timed_method(text, "_onRequest", "channel, topic", "'request'", "{ms: ChromeUtils.now() - t, url: channel.URI?.spec}")
        text = timed_method(text, "_onResponse", "fromCache, httpChannel, topic", "'response'",
                            "{ms: ChromeUtils.now() - t, url: httpChannel.URI?.spec}")
    elif name.endswith("juggler/components/Juggler.js") and preload:
        head = "        TargetRegistry.markDriven();\n"
        if text.count(head) != 1:
            raise RuntimeError(f"markDriven() is called {text.count(head)} times")
        text = text.replace(head, head + "        Services.ppmm.loadProcessScript('resource://gre/modules/juggler/Preload.js', true);\n")
    return text


PRELOAD = """'use strict';
if (Services.appinfo.processType === Ci.nsIXULRuntime.PROCESS_TYPE_CONTENT) {
  const base = 'resource://gre/modules/juggler/';
  const attempt = (when, file) => {
    const t = ChromeUtils.now();
    let failed = null;
    try {
      ChromeUtils.importESModule(base + file);
    } catch (e) {
      failed = [String(e), String(e?.result), String(e?.filename), e?.lineNumber, String(e?.stack).slice(0, 300)].join(' | ');
    }
    %s
    return !failed;
  };
  const all = when => ['content/JugglerFrameChild.sys.mjs', 'Helper.js', 'Trace.js', 'content/main.js'].map(f => attempt(when, f))[0] || attempt(when + '-again', 'content/JugglerFrameChild.sys.mjs');
  if (!all('now')) Services.tm.dispatchToMainThread(() => { if (!all('tick')) Services.tm.idleDispatchToMainThread(() => all('idle')); });
}
""" % said("'preload'", "{ms: ChromeUtils.now() - t, failed, type: when + ' ' + file + (failed ? ' FAILED' : ' ok')}")


def entries(omni: Path):
    """(name, bytes) of every entry, read from the central directory (zipfile does not read the optimized layout of omni.ja)."""
    data = omni.read_bytes()
    at = data.find(b"PK\x01\x02")
    while at >= 0 and data[at:at + 4] == b"PK\x01\x02":
        method, = struct.unpack_from("<H", data, at + 10)
        csize, = struct.unpack_from("<I", data, at + 20)
        nlen, extra, comment = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + nlen].decode("utf-8")
        lnlen, lextra = struct.unpack_from("<HH", data, local + 26)
        start = local + 30 + lnlen + lextra
        raw = data[start:start + csize]
        yield name, zlib.decompress(raw, -15) if method == 8 else raw
        at += 46 + nlen + extra + comment


def traced_copy(binary: Path, to: Path, preload: bool, timed: bool = True) -> Path:
    shutil.copytree(binary.parent, to, symlinks=True)
    omni = to / "omni.ja"
    done, made = set(), to / "omni.new"
    with zipfile.ZipFile(made, "w", zipfile.ZIP_STORED) as out:
        total = 0
        for name, body in entries(omni):
            if name.startswith("jsloader/") and "juggler" in name:
                continue
            if "juggler/" in name and name.endswith((".js", ".mjs")):
                text = body.decode("utf-8")
                changed = instrument(name, text, preload, timed)
                if changed != text:
                    done.add(name.rsplit("/", 1)[1])
                    body = changed.encode("utf-8")
                if preload and name.endswith("juggler/Trace.js"):
                    out.writestr(name[:-len("Trace.js")] + "Preload.js", PRELOAD)
            out.writestr(name, body)
            total += 1
    os.replace(made, omni)
    wanted = ({"JugglerFrameChild.sys.mjs", "main.js", "NetworkObserver.js", "SimpleChannel.js"} if timed else set()) | ({"Juggler.js"} if preload else set())
    if done != wanted:
        raise RuntimeError(f"instrumented {sorted(done)}, wanted {sorted(wanted)}")
    print(f"{to.name}: {total} entries, instrumented {sorted(done)}", flush=True)
    return to / binary.name


@contextlib.contextmanager
def ours_at(binary: Path, trace, trust_model: Path, dpr: float, work: Path):
    """Ours as the bank drives it, on a copy of the engine, with the Juggler trace written under `trace`."""
    from invisible_playwright import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="traced-", dir=work))
    run.cells.copy_trust_model(trust_model, profile)
    if trace:
        trace = trace.resolve()  # the browser reads it from its own working folder
        trace.mkdir(parents=True, exist_ok=True)
        os.environ["INVISIBLE_JUGGLER_TRACE_DIR"] = str(trace)
    manager = InvisiblePlaywright(seed=run.SEED, binary_path=str(binary), headless=True, humanize=False, show_cursor=False, profile_dir=profile,
                                  timezone=run.ZONE, locale=run.LANGUAGE)
    try:
        context = manager.__enter__()
    finally:
        os.environ.pop("INVISIBLE_JUGGLER_TRACE_DIR", None)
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
        manager.__exit__(None, None, None)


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
    traced = traced_copy(binary, work / "traced", preload=False)
    early = traced_copy(binary, work / "early", preload=True)
    quiet = traced_copy(binary, work / "quiet", preload=True, timed=False)
    retail = run.retail.retail_executable()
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
                    mine = up("both", run.ours(trust_model, dpr))
                    seen = up("traced", apart(ours_at(traced, args.out / "trace" / f"traced-{block}", trust_model, dpr, work)))
                    silent = up("quiet", apart(ours_at(quiet, None, trust_model, dpr, work)))
                    preloaded = up("early", apart(ours_at(early, args.out / "trace" / f"early-{block}", trust_model, dpr, work)))
                    arms = [(name, go) for name, go in (("retail", theirs and theirs.go), ("both", mine), ("traced", seen), ("early", preloaded), ("quiet", silent)) if go]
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
    summary, failures = {}, {}
    for trace in sorted((args.out / "trace").glob("*/*.jsonl")):
        arm = trace.parent.name.rsplit("-", 1)[0]
        for line in trace.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if record.get("where") != "probe":
                continue
            detail = record.get("detail") or {}
            key = (arm, record["what"], detail.get("type", ""))
            summary.setdefault(key, []).append(detail.get("ms", 0))
            if detail.get("failed"):
                text = f"{detail.get('type')}: {detail['failed']}"
                failures[text] = failures.get(text, 0) + 1
    for key, values in sorted(summary.items()):
        values.sort()
        print(f"TRACE {key}: n={len(values)} median={values[len(values) // 2]:.2f} p90={values[int(len(values) * .9)]:.2f} sum={sum(values):.0f}", flush=True)
    for text, n in sorted(failures.items(), key=lambda one: -one[1])[:12]:
        print(f"PRELOAD failed x{n} {text}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

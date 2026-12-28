"""Probe: does a browser ask for a visited page a third time? A measurement, not a test, never merged.

A local server writes down every request. A trial is "two visits asked, N loads seen": more than two is the extra
load. Times are seconds from the moment the browser process is started.

Arms
  ours-fresh, ours-used, ours-ctx, ours-launch, ours-both
              the package with the engine under test: no proxy, a profile used once before, a proxy on the context,
              a proxy at launch, both.
  ru          Mozilla's release, a profile used once before, nobody driving it: the address on the command line, then
              the same address again, as a second `firefox URL`, as soon as the first was served.
  ru-twice    the same, the address twice on the command line.
  ru-at       the release already open on about:blank, then two `firefox URL` at set instants from its start.
  inuse       the release driven by its own Marionette, a profile used once before.
  new         the release driven by Marionette on a profile nobody used (the control of an older measurement).
  --proxy     (ru, inuse) the release goes through a local HTTP proxy set by preference.
  --sql       the storage layer logs its statements (MOZ_LOG), which says when the list of top sites is read.
  --lead-sweep  wait 0, 0.5, 1, 2, 4 or 8 s before the first visit.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime
import http.server
import json
import os
import re
import shutil
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PAGE = b"""<!doctype html><title>Network fixture</title>
<a id="popup" target="_blank" href="/popup">Open site page</a>
<script>
fetch('/EventOccurred', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{"a":1}'});
const xhr = new XMLHttpRequest();
xhr.open('GET', '/Recalc');
xhr.send();
</script>
"""

LEADS = (0, 0.5, 1, 2, 4, 8)
AT = (0.3, 0.8, 1.5, 2.5)

#: The terms of use already accepted and no welcome page: what a profile of somebody who has used Firefox holds.
USED = {
    "browser.preonboarding.enabled": False,
    "termsofuse.acceptedVersion": 4,
    "termsofuse.acceptedDate": "1797336000000",
    "termsofuse.firstAcceptedDate": "1785573000000",
    "browser.aboutwelcome.enabled": False,
    "startup.homepage_welcome_url": "",
    "browser.startup.homepage_override.mstone": "ignore",
    "browser.shell.checkDefaultBrowser": False,
}


class Site:
    def __init__(self, host):
        self.log = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def note(self):
                outer.log.append({
                    "at": time.time(), "port": self.client_address[1], "m": self.command, "path": self.path,
                    "cookie": "Cookie" in self.headers,
                    "fetch": "/".join(self.headers.get("Sec-Fetch-" + h, "-") for h in ("Site", "Mode", "Dest")),
                })

            def reply(self, status, content_type, body, cookie=False):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                if cookie:
                    self.send_header("Set-Cookie", "session=probe; Path=/; HttpOnly")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self.note()
                if self.path == "/":
                    self.reply(200, "text/html; charset=utf-8", PAGE, cookie=True)
                else:
                    self.reply(200, "application/json", b'{"result":"read"}')

            def do_POST(self):
                self.note()
                self.rfile.read(int(self.headers["Content-Length"]))
                self.reply(201, "application/json", b'{"result":"booked"}', cookie=True)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer((host, 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = "http://%s:%d/" % (host, self.httpd.server_port)

    def loads(self):
        return [row for row in list(self.log) if row["m"] == "GET" and row["path"] == "/"]

    async def wait_loads(self, count, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if len(self.loads()) >= count:
                return True
            await asyncio.sleep(0.05)
        return False

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def own_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("10.255.255.255", 9))
        return probe.getsockname()[0]


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Proxy:
    """A forwarding HTTP proxy (CONNECT and absolute URLs) that remembers what it carried, and from which port."""

    def __init__(self):
        self.ports, self.lines = set(), []

    async def __aenter__(self):
        self.server = await asyncio.start_server(self.serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        self.settings = {"server": "http://127.0.0.1:%d" % self.port}
        return self

    async def __aexit__(self, *error):
        self.server.close()

    def note(self, method, target, far_writer):
        self.ports.add(far_writer.get_extra_info("sockname")[1])
        self.lines.append((method.decode("latin-1"), target.decode("latin-1")))

    async def serve(self, reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            first, _, rest = head.partition(b"\r\n")
            method, target, version = first.split(b" ", 2)
            if method == b"CONNECT":
                host, _, port = target.rpartition(b":")
                far_reader, far_writer = await asyncio.open_connection(host.decode().strip("[]"), int(port))
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                self.note(method, target, far_writer)
            else:
                host, _, path = target.partition(b"//")[2].partition(b"/")
                name, _, port = host.partition(b":")
                far_reader, far_writer = await asyncio.open_connection(name.decode(), int(port or 80))
                lines = [line for line in rest.split(b"\r\n") if line and not line.lower().startswith(
                    (b"proxy-connection:", b"connection:"))]
                lines += [b"Connection: close"]
                self.note(method, target, far_writer)
                far_writer.write(b"\r\n".join([method + b" /" + path + b" " + version, *lines]) + b"\r\n\r\n")

            async def pipe(source, sink):
                try:
                    while data := await source.read(65536):
                        sink.write(data)
                        await sink.drain()
                finally:
                    sink.close()

            await asyncio.gather(pipe(reader, far_writer), pipe(far_reader, writer), return_exceptions=True)
        except (OSError, ValueError, asyncio.IncompleteReadError):
            writer.close()


class Marionette:
    """The smallest client of the protocol the release binary ships: length, colon, JSON."""

    def __init__(self, reader, writer):
        self.reader, self.writer, self.sent = reader, writer, 0

    async def read(self):
        size = (await self.reader.readuntil(b":"))[:-1]
        return json.loads(await self.reader.readexactly(int(size)))

    async def call(self, name, params):
        self.sent += 1
        data = json.dumps([0, self.sent, name, params]).encode()
        self.writer.write(b"%d:" % len(data) + data)
        await self.writer.drain()
        _, _, error, result = await asyncio.wait_for(self.read(), 90)
        if error:
            raise RuntimeError("%s: %s" % (name, str(error)[:200]))
        return result

    @classmethod
    async def connect(cls, port):
        for _ in range(600):
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", port)
                client = cls(reader, writer)
                await asyncio.wait_for(client.read(), 30)
                return client
            except (OSError, asyncio.IncompleteReadError):
                await asyncio.sleep(0.1)
        raise RuntimeError("Marionette never answered")


# --- the statements of the storage layer -------------------------------------------------------------------------

STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC")


def top_site_reads(folder):
    """The instants at which the list of top sites was read, and how many statements the log holds at all."""
    reads, statements = [], 0
    for path in Path(folder).glob("*"):
        stamp = None
        with open(path, encoding="utf-8", errors="replace") as handle:
            recent = []
            for line in handle:
                found = STAMP.match(line)
                if found:
                    stamp = datetime.datetime.strptime(found[1], "%Y-%m-%d %H:%M:%S.%f").replace(
                        tzinfo=datetime.timezone.utc).timestamp()
                    recent = []
                    if "TRACE_STMT" in line:
                        statements += 1
                recent.append(line)
                if "ORDER BY frecency DESC" in line and any("frecency >= " in item for item in recent):
                    reads.append(stamp)
                    recent = []
                elif len(recent) > 200:
                    del recent[:100]
    return sorted(value for value in reads if value), statements


def sql_environment(folder):
    return {"MOZ_LOG": "timestamp,sync,mozStorage:4", "MOZ_LOG_FILE": str(Path(folder, "storage"))}


# --- Mozilla's release -------------------------------------------------------------------------------------------

class Release:
    """One profile of the release binary and every process started on it."""

    def __init__(self, binary, prefs, sql=False):
        self.binary = binary
        self.profile = tempfile.mkdtemp(prefix="probe-release-")
        self.logs = tempfile.mkdtemp(prefix="probe-log-") if sql else None
        self.processes = []
        self.write(prefs)

    def write(self, prefs):
        lines = ['user_pref("%s", %s);' % (name, json.dumps(value)) for name, value in prefs.items()]
        Path(self.profile, "user.js").write_text("\n".join(lines) + "\n", encoding="ascii")

    def start(self, *args, waiting=True, log=True):
        command = [self.binary, "-profile", self.profile, *args]
        if os.name == "nt" and waiting:
            command.insert(1, "-wait-for-browser")
        environment = dict(os.environ)
        if self.logs and log:
            environment.update(sql_environment(self.logs))
        options = {} if os.name == "nt" else {"start_new_session": True}
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   env=environment, **options)
        self.processes.append(process)
        return process

    def running(self):
        import psutil

        found = []
        for process in psutil.process_iter(["cmdline"]):
            if self.profile in (process.info["cmdline"] or []):
                found.append(process)
        return found

    def stop(self):
        import psutil

        tree = {}
        for process in self.running():
            try:
                for item in [process, *process.children(recursive=True)]:
                    tree[item.pid] = item
            except psutil.NoSuchProcess:
                pass
        for item in tree.values():
            try:
                item.kill()
            except psutil.NoSuchProcess:
                pass
        psutil.wait_procs(list(tree.values()), timeout=20)
        for process in self.processes:
            try:
                process.wait(20)
            except subprocess.TimeoutExpired:
                process.kill()
        self.processes = []

    def remove(self):
        self.stop()
        shutil.rmtree(self.profile, ignore_errors=True)
        if self.logs:
            shutil.rmtree(self.logs, ignore_errors=True)


async def warm_up(release, prefs):
    """Use the profile once: start, wait until the browser has finished starting, quit as a person would."""
    port = free_port()
    release.write({**prefs, "marionette.port": port, "remote.prefs.recommended": False})
    process = release.start("-marionette", "about:blank", log=False)
    client = await Marionette.connect(port)
    await client.call("WebDriver:NewSession", {})
    await asyncio.sleep(10)
    await client.call("Marionette:Quit", {"flags": ["eForceQuit"]})
    client.writer.close()
    await asyncio.to_thread(process.wait, 60)
    await asyncio.to_thread(release.stop)


def places(profile, host):
    copy = tempfile.mkdtemp(prefix="probe-db-")
    try:
        for name in ("places.sqlite", "places.sqlite-wal"):
            if Path(profile, name).exists():
                shutil.copy(Path(profile, name), copy)
        database = sqlite3.connect(os.path.join(copy, "places.sqlite"))
        rows = database.execute("SELECT visit_count, frecency, recalc_frecency FROM moz_places WHERE url LIKE ?",
                                ("http://%s%%" % host,)).fetchall()
        database.close()
        return rows
    except Exception as error:
        return "%s: %s" % (type(error).__name__, error)
    finally:
        shutil.rmtree(copy, ignore_errors=True)


async def release_trial(arm, index, site, args, proxy):
    prefs = {} if arm == "new" else dict(USED)
    if proxy:
        prefs.update({"network.proxy.type": 1, "network.proxy.http": "127.0.0.1",
                      "network.proxy.http_port": proxy.port, "network.proxy.ssl": "127.0.0.1",
                      "network.proxy.ssl_port": proxy.port, "network.proxy.no_proxies_on": ""})
    release = Release(args.release, prefs, args.sql)
    row = {}
    try:
        port = None
        if arm != "new":
            await warm_up(release, prefs)
        if arm in ("inuse", "new"):
            port = free_port()
            release.write({**prefs, "marionette.port": port, "remote.prefs.recommended": False})
        else:
            release.write(prefs)
        begun = time.time()
        row["spawn"] = begun
        if arm == "ru":
            release.start(site.url)
            if not await site.wait_loads(1, 60):
                raise RuntimeError("the page was never asked for")
            await asyncio.sleep(args.gap)
            release.start(site.url, waiting=False, log=False)
            await site.wait_loads(2, 30)
        elif arm == "ru-twice":
            release.start(site.url, site.url)
            await site.wait_loads(2, 60)
        elif arm == "ru-at":
            target = AT[index % len(AT)]
            row["at"] = target
            release.start("about:blank")
            await asyncio.sleep(max(0, begun + target - time.time()))
            release.start(site.url, waiting=False, log=False)
            if not await site.wait_loads(1, 60):
                raise RuntimeError("the page was never asked for")
            await asyncio.sleep(args.gap)
            release.start(site.url, waiting=False, log=False)
            await site.wait_loads(2, 30)
        else:
            release.start("-marionette", "about:blank")
            client = await Marionette.connect(port)
            await client.call("WebDriver:NewSession", {})
            row["session"] = round(time.time() - begun, 2)
            for step in (1, 2):
                await client.call("WebDriver:Navigate", {"url": site.url})
                await asyncio.sleep(args.gap)
        await asyncio.sleep(args.dwell)
        if arm in ("inuse", "new"):
            client.writer.close()
        await asyncio.to_thread(release.stop)
        row["places"] = places(release.profile, site.url.split("//")[1].split(":")[0])
        if args.sql:
            row["reads"], row["statements"] = top_site_reads(release.logs)
    finally:
        await asyncio.to_thread(release.remove)
    return row


# --- the package with the engine under test ------------------------------------------------------------------------

SPAWNED = {}
SQL_FOLDERS = {}


def note_spawns():
    """Read the instant each browser of the package is started, told apart by a preference of its profile."""
    from invisible_core.juggler import connection

    for name in ("_spawn_windows", "_spawn_posix"):
        real = getattr(connection, name)

        def spawn(executable, argv, env, real=real):
            trial = None
            try:
                profile = argv[argv.index("-profile") + 1]
                for file in ("user.js", "prefs.js"):
                    path = Path(profile, file)
                    if not path.exists():
                        continue
                    found = re.search(r'"probe\.trial",\s*(\d+)', path.read_text("utf-8", "replace"))
                    if found:
                        trial = int(found[1])
                        break
            except (ValueError, OSError, IndexError):
                pass
            if trial is not None:
                SPAWNED[trial] = time.time()
                if trial in SQL_FOLDERS:
                    env = {**env, **sql_environment(SQL_FOLDERS[trial])}
            return real(executable, argv, env)

        setattr(connection, name, spawn)


async def visits(page, site, args, lead):
    await asyncio.sleep(lead)
    for step in (1, 2):
        await page.goto(site.url, wait_until="networkidle")
    await asyncio.sleep(args.dwell)


async def ours_trial(arm, index, site, args, lead):
    from invisible_playwright.async_api import InvisiblePlaywright

    common = {"headless": True, "binary_path": os.environ["FF_EXE"], "extra_prefs": {"probe.trial": index}}
    row = {}
    if args.sql:
        SQL_FOLDERS[index] = tempfile.mkdtemp(prefix="probe-log-")
    try:
        if arm == "ours-fresh":
            async with InvisiblePlaywright(**common) as browser:
                await visits(await browser.new_page(), site, args, lead)
        elif arm == "ours-used":
            profile = tempfile.mkdtemp(prefix="probe-used-")
            try:
                async with InvisiblePlaywright(profile_dir=profile, **common) as context:
                    await (await context.new_page()).goto("about:blank")
                    await asyncio.sleep(10)
                if args.sql:
                    shutil.rmtree(SQL_FOLDERS[index], ignore_errors=True)
                    SQL_FOLDERS[index] = tempfile.mkdtemp(prefix="probe-log-")
                async with InvisiblePlaywright(profile_dir=profile, **common) as context:
                    await visits(await context.new_page(), site, args, lead)
            finally:
                shutil.rmtree(profile, ignore_errors=True)
        else:
            async with Proxy() as a, Proxy() as b:
                launch = {"ours-ctx": None, "ours-launch": a, "ours-both": b}[arm]
                context = {"ours-ctx": a, "ours-launch": None, "ours-both": a}[arm]
                async with InvisiblePlaywright(proxy=launch.settings if launch else None, **common) as browser:
                    held = await browser.new_context(**({"proxy": context.settings} if context else {}))
                    await visits(await held.new_page(), site, args, lead)
                proxies = {"A": a, "B": b}
                here = site.url.split("//")[1].rstrip("/")
                row["roads"] = road_of(site, proxies)
                row["proxy_saw"] = saw(proxies, here)
        row["spawn"] = SPAWNED.get(index)
        if args.sql:
            row["reads"], row["statements"] = top_site_reads(SQL_FOLDERS[index])
    finally:
        folder = SQL_FOLDERS.pop(index, None)
        if folder:
            shutil.rmtree(folder, ignore_errors=True)
    return row


def road_of(site, proxies):
    return [next((letter for letter, proxy in proxies.items() if row["port"] in proxy.ports), "direct")
            for row in site.loads()]


def saw(proxies, here):
    return {letter: [" ".join(line) for line in proxy.lines if here in line[1]]
            for letter, proxy in proxies.items()}


# --- the run -----------------------------------------------------------------------------------------------------

async def run(args):
    ours = args.arm.startswith("ours")
    if ours:
        note_spawns()
    gate = asyncio.Semaphore(args.concurrency)

    async def trial(index):
        async with gate:
            proxied = args.proxy or args.arm in ("ours-ctx", "ours-launch", "ours-both")
            site = Site(own_address() if proxied else "127.0.0.1")
            lead = LEADS[index % len(LEADS)] if args.lead_sweep else 0
            row = {"name": args.name, "os": sys.platform, "shard": args.shard, "trial": index, "lead": lead}
            try:
                async with asyncio.timeout(args.dwell + 300):
                    if ours:
                        row.update(await ours_trial(args.arm, index, site, args, lead))
                    elif args.proxy:
                        async with Proxy() as proxy:
                            row.update(await release_trial(args.arm, index, site, args, proxy))
                            row["roads"] = road_of(site, {"A": proxy})
                            row["proxy_saw"] = saw({"A": proxy}, site.url.split("//")[1].rstrip("/"))
                    else:
                        row.update(await release_trial(args.arm, index, site, args, None))
            except Exception as error:  # a broken trial is counted, never hidden
                row["error"] = "%s: %s" % (type(error).__name__, re.sub(r"tk1\.[\w.-]+", "[key]", str(error))[:300])
            loads = site.loads()
            site.close()
            begun = row.pop("spawn", None)

            def since(value):
                return round(value - begun, 2) if begun else None

            row["loads"] = [since(item["at"]) for item in loads]
            if "reads" in row:
                row["reads"] = [since(value) for value in row["reads"][:6]]
            if "error" not in row and len(loads) < 2:
                row["error"] = "the page was asked for %d times only" % len(loads)
            row["extra"] = 0 if "error" in row else len(loads) - 2
            if row["extra"] or "error" in row:
                row["detail"] = [(since(item["at"]), item["m"], item["path"], "cookie" if item["cookie"] else
                                  "nocookie", item["fetch"]) for item in site.log]
            print("TRIAL", json.dumps(row), flush=True)

    await asyncio.gather(*(trial(index) for index in range(args.trials)))


def middle(values):
    values = [value for value in values if value is not None]
    if not values:
        return "-"
    return "%.2f (%.2f..%.2f)" % (statistics.median(values), min(values), max(values))


def report(folder):
    rows = []
    for path in sorted(Path(folder).rglob("probe.log")):
        for line in path.read_text("utf-8", "replace").splitlines():
            if line.startswith("TRIAL "):
                rows.append(json.loads(line[6:]))
    groups = {}
    for row in rows:
        groups.setdefault((row["os"], row["name"]), []).append(row)
    for (system, name), group in sorted(groups.items()):
        good = [row for row in group if "error" not in row]
        extra = [row for row in good if row["extra"] > 0]
        print("\n== %s %s: %d trials, %d errors, %d with an extra load" % (
            system, name, len(group), len(group) - len(good), len(extra)))
        shards = {}
        for row in good:
            shards.setdefault(row["shard"], []).append(row)
        print("   per machine:", ", ".join("%s: %d/%d" % (shard, sum(r["extra"] > 0 for r in items), len(items))
                                           for shard, items in sorted(shards.items())))
        for label, key in (("visit 1", 0), ("visit 2", 1), ("extra load", 2)):
            print("   %-22s %s" % (label, middle([r["loads"][key] for r in good if len(r["loads"]) > key])))
        for key in ("lead", "at"):
            values = sorted({r[key] for r in good if key in r})
            if len(values) > 1:
                print("   extra by %-13s %s" % (key, ", ".join("%s: %d/%d" % (
                    value, sum(r["extra"] > 0 for r in good if r.get(key) == value),
                    sum(1 for r in good if r.get(key) == value)) for value in values)))
        if any("session" in r for r in good):
            print("   %-22s %s" % ("session ready", middle([r.get("session") for r in good])))
        if any("reads" in r for r in good):
            print("   %-22s %s" % ("first read of the list", middle([r["reads"][0] for r in good if r.get("reads")])))
            print("   reads before visit 2   %d/%d, statements logged %s" % (
                sum(1 for r in good if r.get("reads") and len(r["loads"]) > 1 and r["reads"][0] < r["loads"][1]),
                len(good), middle([r.get("statements") for r in good])))
            for row in good:
                print("      trial %s/%s extra %s reads %s loads %s" % (
                    row["shard"], row["trial"], row["extra"], row.get("reads"), row["loads"]))
        if any("roads" in r for r in good):
            roads = {}
            for row in good:
                key = "/".join(row["roads"])
                roads[key] = roads.get(key, 0) + 1
            print("   roads of the loads    ", roads)
            methods = {}
            for row in good:
                for lines in row.get("proxy_saw", {}).values():
                    for line in lines:
                        methods[line.split(" ")[0]] = methods.get(line.split(" ")[0], 0) + 1
            print("   asked of the proxy    ", methods)
        for row in extra[:4]:
            print("   example", row["shard"], row["trial"], row.get("detail"))
        errors = {}
        for row in group:
            if "error" in row:
                errors[row["error"][:160]] = errors.get(row["error"][:160], 0) + 1
        for text, count in sorted(errors.items(), key=lambda item: -item[1])[:4]:
            print("   error x%d: %s" % (count, text))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--arm", choices=("ours-fresh", "ours-used", "ours-ctx", "ours-launch", "ours-both",
                                          "ru", "ru-twice", "ru-at", "inuse", "new"))
    parser.add_argument("--name", default="")
    parser.add_argument("--shard", type=int, default=1)
    parser.add_argument("--trials", type=int, default=48)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--dwell", type=float, default=40)
    parser.add_argument("--gap", type=float, default=0.5)
    parser.add_argument("--proxy", action="store_true")
    parser.add_argument("--sql", action="store_true")
    parser.add_argument("--lead-sweep", action="store_true")
    parser.add_argument("--release", default="")
    parser.add_argument("--report", default="")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    args.name = args.name or args.arm
    asyncio.run(run(args))


if __name__ == "__main__":
    main()

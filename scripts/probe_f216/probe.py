"""F216 study: how many closed page windows stay alive in the parent process.

Usage: python probe.py <work dir> <stock firefox> <our firefox> <our patched firefox> <patched seal>
Local server only; no proxy. The windows are counted with chrome JavaScript over Marionette, in all three arms; ours run
with Juggler (launched by InvisiblePlaywright). Nothing waits on a clock: page load and window close are events.
"""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import traceback

PAGES = 20
PORT = 8443
WORK = ["", ""]  # where the logs of this arm are kept, and its name


def names_of(prefix):
    return ["%s%s.probe.test" % (prefix, n) for n in "abc"]


def every_name():
    return names_of("") + [n for i in range(PAGES) for n in names_of("p%d" % i)]


def make_certificates(d):
    def ssl(*args):
        subprocess.run(["openssl", *args], check=True, capture_output=True)
    ssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=probe ca", "-keyout", d + "/ca.key",
        "-out", d + "/ca.pem", "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign")
    ssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=leaf", "-keyout", d + "/leaf.key", "-out", d + "/leaf.csr")
    for name in every_name():
        with open(d + "/ext", "w") as f:
            f.write("subjectAltName=DNS:%s\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n" % name)
        ssl("x509", "-req", "-in", d + "/leaf.csr", "-CA", d + "/ca.pem", "-CAkey", d + "/ca.key", "-CAcreateserial",
            "-days", "2", "-extfile", d + "/ext", "-out", d + "/%s.pem" % name)
    return "".join(l for l in open(d + "/ca.pem").read().splitlines() if "-----" not in l)


class Marionette:
    def __init__(self, port):
        deadline = time.monotonic() + 90
        while True:  # the port opening has no event to wait on; nothing measured depends on it
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=300)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.2)
        self.buffer = b""
        self.ident = 0
        self._read()
        self.call("WebDriver:NewSession", {})

    def _read(self):
        while True:
            head, sep, rest = self.buffer.partition(b":")
            if sep and len(rest) >= int(head):
                self.buffer = rest[int(head):]
                return json.loads(rest[:int(head)])
            data = self.sock.recv(65536)
            if not data:
                raise RuntimeError("marionette closed the connection")
            self.buffer += data

    def call(self, command, params):
        self.ident += 1
        body = json.dumps([0, self.ident, command, params]).encode()
        self.sock.sendall(b"%d:%s" % (len(body), body))
        _, _, error, result = self._read()
        if error:
            raise RuntimeError("%s: %s" % (command, error.get("message")))
        return result

    def chrome(self, script, args=(), asynchronous=False):
        self.call("Marionette:SetContext", {"value": "chrome"})
        try:
            command = "WebDriver:ExecuteAsyncScript" if asynchronous else "WebDriver:ExecuteScript"
            return self.call(command, {"script": script, "args": list(args), "newSandbox": False,
                                       "sandbox": "default"}).get("value")
        finally:
            self.call("Marionette:SetContext", {"value": "content"})


TRUST = """Cc["@mozilla.org/security/x509certdb;1"].getService(Ci.nsIX509CertDB).addCertFromBase64(arguments[0], "CTu,,");
globalThis.seen = new Set([...Services.wm.getEnumerator("navigator:browser")]);
globalThis.refs = [];"""

# A weak reference to every browser window that is new since the last look. `seen` must not keep them: it is a WeakSet.
TAKE = """if (globalThis.seen instanceof Set) globalThis.seen = new WeakSet(globalThis.seen);
let fresh = 0;
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  if (!globalThis.seen.has(w)) { globalThis.seen.add(w); globalThis.refs.push(Cu.getWeakReference(w)); fresh++; }
}
return fresh;"""

CLOSED = """const resolve = arguments[arguments.length - 1];
Promise.all(globalThis.refs.map(r => { const w = r.get(); return !w || w.closed ? null :
  new Promise(done => w.addEventListener("unload", done, { once: true })); })).then(() => resolve(true));"""

COLLECT = """const resolve = arguments[arguments.length - 1];
Services.tm.dispatchToMainThread(() => { Cu.forceGC(); Cu.forceCC(); Services.tm.dispatchToMainThread(() => resolve(true)); });"""

COUNT = """return globalThis.refs.filter(r => r.get()).length;"""

DUMP = """const resolve = arguments[arguments.length - 1];
const logs = [];
Cc["@mozilla.org/memory-info-dumper;1"].getService(Ci.nsIMemoryInfoDumper).dumpGCAndCCLogsToFile("f216", true, false, {
  onDump(gc, cc) { logs.push(gc.path, cc.path); },
  onFinish() { resolve(logs); },
});"""


def holders(gc_path, cc_path):
    """Which interfaces the nsXPCWrappedJS of a NetworkRequest have, and who points at them."""
    edges, current = {}, None
    with open(gc_path, errors="replace") as f:
        for line in f:
            if line.startswith("> "):
                part = line.split(None, 3)
                if current and len(part) == 4:
                    edges[current].add(part[3].strip())
            elif line.startswith("0x"):
                current = line.split()[0]
                edges[current] = set()
            else:
                current = None
    requests = {a for a, names in edges.items() if {"_networkObserver", "httpChannel"} <= names}
    nodes, out, current = {}, {}, None
    with open(cc_path, errors="replace") as f:
        for line in f:
            if line.startswith("> "):
                part = line.rstrip("\n").split(" ", 2)
                if current:
                    out[current].append((part[1], part[2] if len(part) > 2 else ""))
            else:
                m = re.match(r"(0x[0-9a-f]+) \[([^\]]*)\] (.*)", line.rstrip("\n"))
                current = m.group(1) if m else None
                if m:
                    nodes[current] = (m.group(2), m.group(3))
                    out[current] = []
    wrappers = {a: n for a, n in nodes.items()
                if n[1].startswith("nsXPCWrappedJS") and any(t in requests for t, _ in out[a])}
    incoming = {a: [] for a in wrappers}
    for source, targets in out.items():
        for target, name in targets:
            if target in incoming:
                incoming[target].append("%s via %s" % (nodes[source][1], name))
    tally = {}
    for a, (flags, name) in wrappers.items():
        key = "%s | CC holders: %s" % (name, sorted(set(incoming[a])) or "none (refcount held outside the CC graph)")
        tally.setdefault(key, []).append(flags)
    return len(requests), {k: "%d wrappers, e.g. %s" % (len(v), v[0]) for k, v in tally.items()}


def prefs_for(port):
    return {"marionette.port": port, "network.dns.localDomains": ",".join(every_name()), "network.trr.mode": 5,
            "remote.prefs.recommended": False}


# The pages of the stock arm driven by chrome script alone: no window handle and no WebDriver command names the window,
# so nothing of the harness can keep it (the WebDriver arm kept 20 of 20 alive in run 51348190669).
OPEN_BY_SCRIPT = """const [url, resolve] = [arguments[0], arguments[arguments.length - 1]];
const w = window.OpenBrowserWindow();
const started = subject => {
  if (subject !== w) return;
  Services.obs.removeObserver(started, "browser-delayed-startup-finished");
  const listener = { onStateChange(browser, progress, request, flags) {
    const P = Ci.nsIWebProgressListener;
    if (!progress.isTopLevel || !(flags & P.STATE_STOP) || !(flags & P.STATE_IS_NETWORK)) return;
    if (browser.currentURI.spec !== url) return;
    w.gBrowser.removeTabsProgressListener(listener);
    resolve(true);
  } };
  w.gBrowser.addTabsProgressListener(listener);
  w.gBrowser.selectedBrowser.loadURI(Services.io.newURI(url),
      { triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal() });
};
Services.obs.addObserver(started, "browser-delayed-startup-finished");
globalThis.current = Cu.getWeakReference(w);"""

CLOSE_BY_SCRIPT = """globalThis.current.get().close(); return true;"""


def drive(marionette, open_page, close_page):
    for i in range(PAGES):
        handle = open_page(i)
        assert marionette.chrome(TAKE) == 1, "page %d did not open exactly one new window" % i
        close_page(handle)
    marionette.chrome(CLOSED, asynchronous=True)
    for _ in range(3):
        marionette.chrome(COLLECT, asynchronous=True)
    alive = marionette.chrome(COUNT)
    opened = marionette.chrome("return globalThis.refs.length;")
    return opened, alive


def url_of(scenario, i):
    prefix = "" if scenario == "shared" else "p%d" % i
    return "https://%sa.probe.test:%d/page?p=%s&n=%d" % (prefix, PORT, prefix, i)


def finish(marionette, ca, opened, alive):
    result = {"opened": opened, "alive": alive}
    if alive:
        gc_path, cc_path = marionette.chrome(DUMP, asynchronous=True)
        for path in (gc_path, cc_path):
            shutil.copy(path, "%s/%s-%s" % (WORK[0], WORK[1], os.path.basename(path)))
        result["network_requests_alive"], result["wrappers"] = holders(gc_path, cc_path)
    return result


def run_stock(work, firefox, ca, scenario, port, by_script=False):
    profile = "%s/stock-%s-%d" % (work, scenario, by_script)
    os.makedirs(profile)
    prefs = dict(prefs_for(port), **{"browser.shell.checkDefaultBrowser": False, "browser.aboutwelcome.enabled": False,
                                     "datareporting.policy.dataSubmissionEnabled": False,
                                     "browser.startup.homepage_override.mstone": "ignore"})
    with open(profile + "/user.js", "w") as f:
        f.write("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()))
    process = subprocess.Popen([firefox, "-marionette", "-remote-allow-system-access", "-no-remote", "-profile", profile,
                                "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        m = Marionette(port)
        m.chrome(TRUST, [ca])
        keeper = m.call("WebDriver:GetWindowHandle", {})["value"]

        def open_page(i):
            handle = m.call("WebDriver:NewWindow", {"type": "window"})["handle"]
            m.call("WebDriver:SwitchToWindow", {"handle": handle, "focus": True})
            m.call("WebDriver:Navigate", {"url": url_of(scenario, i)})
            # The sandbox that keeps the references belongs to the window it runs in: every script runs in the keeper.
            m.call("WebDriver:SwitchToWindow", {"handle": keeper, "focus": True})
            return handle

        def close_page(handle):
            m.call("WebDriver:SwitchToWindow", {"handle": handle, "focus": True})
            m.call("WebDriver:CloseWindow", {})
            m.call("WebDriver:SwitchToWindow", {"handle": keeper, "focus": True})

        if by_script:
            open_page = lambda i: m.chrome(OPEN_BY_SCRIPT, [url_of(scenario, i)], asynchronous=True)
            close_page = lambda handle: m.chrome(CLOSE_BY_SCRIPT)
        return finish(m, ca, *drive(m, open_page, close_page))
    finally:
        process.kill()
        process.wait()


def run_ours(work, binary, ca, scenario, port, seal):
    from invisible_playwright import InvisiblePlaywright
    if seal:
        os.environ.update(INVISIBLE_SEAL_FILE=seal, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    with InvisiblePlaywright(seed=1, headless=False, humanize=False, locale="en-US", timezone="Europe/Rome",
                             binary_path=binary, extra_args=["-marionette", "-remote-allow-system-access"],
                             extra_prefs=prefs_for(port)) as browser:
        context = browser.new_context()
        keeper = context.new_page()
        m = Marionette(port)
        m.chrome(TRUST, [ca])

        def open_page(i):
            page = context.new_page()
            page.goto(url_of(scenario, i), wait_until="load")
            return page

        result = finish(m, ca, *drive(m, open_page, lambda page: page.close()))
        keeper.close()
        return result


def main():
    work, stock, ours, patched, seal = sys.argv[1:6]
    ca = make_certificates(work)
    arms = [("stock", stock, None), ("stock-script", stock, None), ("ours", ours, None), ("ours-patched", patched, seal)]
    failed, port = False, 2830
    for scenario in ("shared", "fresh"):
        for arm, binary, arm_seal in arms:
            port += 1
            log = "%s/%s-%s.requests" % (work, arm, scenario)
            open(log, "w").close()
            server = subprocess.Popen(["node", os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.js"), work,
                                       str(PORT), log], stdout=subprocess.PIPE, text=True)
            try:
                assert server.stdout.readline().strip() == "listening"
                # Each arm is its own process: the seal of the patched copy is an environment of that process only.
                code = subprocess.run([sys.executable, __file__, "--arm", work, arm, binary, ca, scenario, str(port),
                                       arm_seal or ""], capture_output=True, text=True, timeout=420)
                lines = open(log).read().split("\n")[:-1]
                protocols = {}
                for line in lines:
                    protocols[line.split()[0]] = protocols.get(line.split()[0], 0) + 1
                if code.returncode:
                    failed = True
                    print("RESULT %s %s FAILED\n%s" % (scenario, arm, (code.stdout + code.stderr)[-3000:]), flush=True)
                else:
                    result = json.loads(code.stdout.strip().splitlines()[-1])
                    print("RESULT %s %s requests=%d protocols=%s %s" %
                          (scenario, arm, len(lines), protocols, json.dumps(result)), flush=True)
            except Exception:
                failed = True
                traceback.print_exc()
            finally:
                server.kill()
                server.wait()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1] == "--arm":
        work, arm, binary, ca, scenario, port, seal = sys.argv[2:9]
        WORK[:] = [work, "%s-%s" % (scenario, arm)]
        if arm.startswith("stock"):
            out = run_stock(work, binary, ca, scenario, int(port), arm == "stock-script")
        else:
            out = run_ours(work, binary, ca, scenario, int(port), seal)
        print(json.dumps(out))
    else:
        main()

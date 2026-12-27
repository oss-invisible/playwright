"""Runs inside a container: our browser (installed as a user installs it) and the official Firefox do the same things, each launched twice.

Every fact is printed as one `FACT {json}` line on stdout, so a read-only container needs no results file. A browser runs in a child of this
script with a deadline that only says "blocked", never a comparison.
"""
import base64
import contextlib
import ctypes
import http.server
import json
import os
import re
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import zlib

ROOT = os.environ.get("PROBE_ROOT", "/opt/probe")
TEXT = "probe text ò"
PAYLOAD = b"probe download " * 64
PAGE = ("<!doctype html><meta charset=utf-8><style>body{margin:0;background:#c00}#t{background:#00c;color:#fff;padding:40px}</style>"
        "<p id=t>" + TEXT + "</p><canvas id=c width=40 height=40></canvas><a id=d href=/file download=probe.bin>file</a>").encode()
CANVAS_JS = ("const c=document.getElementById('c').getContext('2d');c.fillStyle='rgb(0,128,0)';c.fillRect(0,0,40,40);"
             "return Array.from(c.getImageData(5,5,1,1).data).join(',')")
CANVAS_OK = "0,128,0,255"
AVC1_JS = "async () => (await VideoEncoder.isConfigSupported({codec: 'avc1.42001f', width: 640, height: 480})).supported"
#: Where the lab's host writes the cores (`kernel.core_pattern`, set by the workflow): inside the container's own /tmp.
CORES = "/tmp/census-cores"
#: An H.264 video with an AAC track (the sample of Firefox's media tests), and whether it plays to its end and its sound decodes.
PLAY_JS = """async () => {
  const video = document.createElement('video');
  video.muted = true;
  const ended = new Promise(done => { video.onended = () => done(video.currentTime > 0.2); video.onerror = () => done(false); });
  video.src = '/v.mp4';
  video.play().catch(() => {});
  if (!await ended) return false;
  const bytes = await (await fetch('/v.mp4')).arrayBuffer();
  return new OfflineAudioContext(1, 1, 44100).decodeAudioData(bytes).then(buffer => buffer.length > 0, () => false);
}"""
#: Our own tap of Xvfb's stderr, beside the cores: a file of the probe, not one the browser leaves.
XVFB_LOG = "xvfb-%d.err"
DEADLINE = int(os.environ.get("PROBE_DEADLINE", "420"))


def fact(**kw):
    print("FACT " + json.dumps(kw), flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/v.mp4":
            with open(os.path.join(ROOT, "v.mp4"), "rb") as handle:
                video = handle.read()
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(len(video)))
            self.end_headers()
            self.wfile.write(video)
            return
        body, extra = (PAYLOAD, {"Content-Type": "application/octet-stream", "Content-Disposition": "attachment; filename=probe.bin"}) \
            if self.path == "/file" else (PAGE, {"Content-Type": "text/html; charset=utf-8"})
        self.send_response(200)
        for key, value in extra.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d/" % server.server_port


def colours(png):
    """The number of distinct pixels of an 8-bit RGB/RGBA PNG (a blank screenshot has one)."""
    pos, data = 8, b""
    while pos < len(png):
        size, kind = struct.unpack(">I4s", png[pos:pos + 8])
        chunk = png[pos + 8:pos + 8 + size]
        if kind == b"IHDR":
            width, height, depth, ctype = struct.unpack(">IIBB", chunk[:10])
        if kind == b"IDAT":
            data += chunk
        pos += size + 12
    bpp = {2: 3, 6: 4}[ctype]
    raw, stride, prev, seen = zlib.decompress(data), width * bpp, bytearray(width * bpp), set()
    for y in range(height):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b, c = prev[x], prev[x - bpp] if x >= bpp else 0
            if kind == 1:
                line[x] = (line[x] + a) & 255
            elif kind == 2:
                line[x] = (line[x] + b) & 255
            elif kind == 3:
                line[x] = (line[x] + (a + b) // 2) & 255
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        if y % 8 == 0:
            seen.update(bytes(line[i:i + bpp]) for i in range(0, stride, bpp * 8))
    return len(seen)


def host_libavcodec():
    """True when a libavcodec that Firefox can open is on this system: it opens it by soname (libavcodec.so.53 and later)."""
    for major in range(53, 70):
        try:
            ctypes.CDLL("libavcodec.so.%d" % major)
            return True
        except OSError:
            pass
    return False


def judge(seen):
    bad = []
    if seen.get("text") != TEXT:
        bad.append("text=%r" % seen.get("text"))
    if seen.get("canvas") != CANVAS_OK:
        bad.append("canvas=%r" % seen.get("canvas"))
    if seen.get("colours", 0) < 2:
        bad.append("screenshot colours=%r" % seen.get("colours"))
    if not seen.get("download"):
        bad.append("download differs or missing")
    return bad


def tap_xvfb(log):
    """The product starts Xvfb with its output thrown away: keep its stderr, so a failed start says why."""
    real = subprocess.Popen

    class Tap(real):
        def __init__(self, args, *rest, **kw):
            if isinstance(args, (list, tuple)) and args and os.path.basename(str(args[0])) == "Xvfb":
                kw["stderr"] = open(log, "ab")
            super().__init__(args, *rest, **kw)

    subprocess.Popen = Tap


def window_names(display):
    """The names of every window on the display, through the libX11 that GTK brought with it."""
    import ctypes
    x = ctypes.CDLL("libX11.so.6")
    x.XOpenDisplay.restype = ctypes.c_void_p
    x.XDefaultRootWindow.restype = ctypes.c_ulong
    x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x.XQueryTree.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    x.XFetchName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
    x.XCloseDisplay.argtypes = [ctypes.c_void_p]
    d = x.XOpenDisplay(display.encode())
    if not d:
        return ["no connection to the display"]
    names, stack = [], [x.XDefaultRootWindow(d)]
    while stack:
        window = stack.pop()
        name = ctypes.c_char_p()
        if x.XFetchName(d, window, ctypes.byref(name)) and name.value:
            names.append(name.value.decode("utf-8", "replace"))
        root, parent, count = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_uint()
        children = ctypes.POINTER(ctypes.c_ulong)()
        if x.XQueryTree(d, window, ctypes.byref(root), ctypes.byref(parent), ctypes.byref(children), ctypes.byref(count)):
            stack.extend(children[i] for i in range(count.value))
    x.XCloseDisplay(d)
    return sorted(set(names))


#: An engine under test, copied into the image; absent, the package's own fetched engine runs.
ENGINE = os.path.join(ROOT, "engine", "firefox")


def our_binary():
    if os.path.exists(ENGINE):
        return ENGINE
    return next((os.path.join(folder, "firefox") for folder, _, leaves in os.walk(os.environ["INVISIBLE_PLAYWRIGHT_CACHE_DIR"])
                 if "libxul.so" in leaves), None)


def downloads_folder(engine, language):
    """The name of the folder Firefox makes in HOME for downloads in `language`: the `downloadsFolder` string of the browser's own omni.ja for that
    language, then for its primary subtag ("it-IT" runs the pack "it"), then en-US, which Firefox shows for a language it has no strings for.
    Mozilla's packaged omni.ja is not a zip that zipfile reads, so the entry is found by its local header."""
    with open(os.path.join(engine, "omni.ja"), "rb") as handle:
        jar = handle.read()
    for ab in (language, language.split("-")[0], "en-US"):
        name = ("chrome/%s/locale/%s/mozapps/downloads/downloads.properties" % (ab, ab)).encode()
        at = jar.find(name)
        while at >= 0:
            head = at - 30
            # the name is in the central directory too: only a local header has the body behind it
            if head >= 0 and jar[head:head + 4] == b"PK\x03\x04":
                method, size = struct.unpack_from("<H", jar, head + 8)[0], struct.unpack_from("<I", jar, head + 18)[0]
                start = at + len(name) + struct.unpack_from("<H", jar, head + 28)[0]
                body = jar[start:start + size]
                text = (zlib.decompress(body, -15) if method else body).decode("utf-8")
                # a language pack writes "key = value", en-US in the source writes "key=value"
                pairs = (line.partition("=") for line in text.splitlines())
                return next(value.strip() for key, _, value in pairs if key.strip() == "downloadsFolder")
            at = jar.find(name, at + 1)
    raise RuntimeError("no downloadsFolder string in %s" % engine)


def browser_output(binary=None, headless=False):
    """A browser started by hand, with no argument or variable of the product, for a launch that failed: what it prints, the
    windows it opens and whether it is still running."""
    import tempfile
    binary = binary or our_binary()
    if binary is None:
        return "no firefox binary in the cache"
    xvfb = browser = None
    try:
        env = dict(os.environ)
        if not headless:
            read, write = os.pipe()
            xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-nolisten", "tcp"], pass_fds=[write], stderr=subprocess.DEVNULL)
            os.close(write)
            env["DISPLAY"] = ":" + os.read(read, 32).decode().strip()
        log = tempfile.TemporaryFile("w+", errors="replace")
        args = [binary, "-profile", tempfile.mkdtemp(), "-no-remote"] + (["-headless"] if headless else []) + ["about:blank"]
        browser = subprocess.Popen(args, env=env, stdout=log, stderr=log)
        try:
            browser.wait(timeout=20)
        except subprocess.TimeoutExpired:
            pass
        state = "still running" if browser.poll() is None else "exit %s" % browser.returncode
        windows = [] if headless else window_names(env["DISPLAY"])
        log.seek(0)
        return "%s; windows %s\n%s" % (state, windows, log.read()[-900:])
    finally:
        for process in (browser, xvfb):
            if process is not None:
                process.kill()
                process.wait()


def by_hand():
    """Ours and the official Firefox, each with and without a display, in the same container."""
    found = {}
    for label, binary in (("ours", our_binary()), ("ref", os.path.join(ROOT, "ref", "firefox", "firefox"))):
        for headless in (True, False):
            name = "%s-%s" % (label, "headless" if headless else "xvfb")
            try:
                found[name] = browser_output(binary, headless)
            except Exception as error:
                found[name] = "not run: %s" % error
    return found


def crash_backtrace():
    """The stack of the newest core a crashed browser left (the lab's host writes them to CORES), read with gdb installed now:
    a diagnosis added to the fact, never a part of the verdict."""
    cores = sorted(os.listdir(CORES), key=lambda n: os.path.getmtime(os.path.join(CORES, n)), reverse=True) if os.path.isdir(CORES) else []
    binary = our_binary()
    if not cores or binary is None:
        return "no core (%d) or no binary" % len(cores)
    shell("command -v gdb || dnf install -y gdb || (apt-get update && apt-get install -y gdb)")
    out = shell('LD_LIBRARY_PATH="%s" gdb -batch -nx -ex "set print address on" -ex bt -ex "p/x $pc" -ex "x/i $pc" -ex "info proc mappings" "%s" "%s"'
                % (os.path.dirname(binary), binary, os.path.join(CORES, cores[0])))
    frames = [line for line in out.splitlines() if line.startswith("#") or "Program terminated" in line or line.startswith(("=>", "$1"))]
    # Module+offset for every address: what the release's symbol files are indexed by.
    bases, spans = {}, []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].startswith("0x") and parts[-1].startswith("/"):
            start, end = int(parts[0], 16), int(parts[1], 16)
            name = os.path.basename(parts[-1])
            bases[name] = min(start, bases.get(name, start))
            spans.append((start, end, name))

    def place(match):
        address = int(match.group(0), 16)
        name = next((n for start, end, n in spans if start <= address < end), None)
        return match.group(0) if name is None else "%s+0x%x" % (name, address - bases[name])

    return "\n".join(re.sub(r"0x[0-9a-f]{6,}", place, line)[:300] for line in frames[:40]) or out[-2000:]


def without_traces(diagnose):
    """A diagnosis of a failed launch makes files of its own (a profile for each browser run by hand, crash reports, a display socket): they
    are removed when it ends, so the leftovers of a cell are those of the product and of nobody else."""
    before = files()
    try:
        return diagnose()
    finally:
        for path in sorted(files() - before, key=len, reverse=True):
            try:
                os.rmdir(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
            except OSError:
                pass


def profile_lock(binary):
    """The target of the profile's `lock` link of the running browser started from `binary`, or None. Firefox writes it as
    "<address>:+<pid>", the address being what the machine's own host name resolves to, or 127.0.0.1 when it does not look it up."""
    home = os.path.dirname(os.path.realpath(binary))
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % entry, "rb") as handle:
                args = handle.read().decode("utf-8", "replace").split("\0")
            if "-contentproc" in args or os.path.dirname(os.path.realpath(args[0])) != home:
                continue
            flag = next(a for a in ("-profile", "--profile") if a in args)
            return os.readlink(os.path.join(args[args.index(flag) + 1], "lock"))
        except (OSError, StopIteration, IndexError):
            continue
    return None


def lock_findings(target):
    """What is wrong with our profile lock: a lock with an address other than the loopback one means the machine's own host name was
    looked up, and a lock that was not found shows nothing."""
    if (target or "").startswith("127.0.0.1:"):
        return []
    return ["the profile lock is %r, not on 127.0.0.1" % target]


def name_the_tracking_volume():
    """Name the volume the lab mounted for the tracking directory (PROBE_TRACKING): what the product stores there on purpose is then not counted as left
    behind. It is named where the product could write a directory of its own, the one of the user data or the temporary one it falls back to
    (`invisible_core.tracking.directory`). ⛔ Asked without making either: `directory` makes the first, and the cell counted it as left behind."""
    volume = os.environ.get("PROBE_TRACKING")
    if not volume:
        return
    import platformdirs

    folders = [tempfile.gettempdir()]
    with contextlib.suppress(RuntimeError):    # a user with no HOME and no line in the password file has no user data directory
        folders.insert(0, os.path.join(platformdirs.user_data_dir("invisible-playwright"), "tracking"))
    for folder in folders:
        folder = os.path.abspath(folder)
        while not os.path.isdir(folder):
            folder = os.path.dirname(folder)
        try:
            with tempfile.TemporaryFile(dir=folder):
                pass
        except OSError:
            continue
        os.environ["INVISIBLE_TRACKING_DIR"] = volume
        return


def run_ours(url, launch):
    seen, step = {}, "import"
    log = os.path.join(CORES, XVFB_LOG % os.getpid())
    try:
        tap_xvfb(log)
        from invisible_playwright import InvisiblePlaywright
        step = "launch"
        name_the_tracking_volume()
        given = {}
        if os.path.exists(ENGINE):
            given["binary_path"] = ENGINE
            seal = os.path.join(ROOT, "engine", "seal.json")
            if os.path.exists(seal):
                os.environ["INVISIBLE_SEAL_FILE"] = seal
        with InvisiblePlaywright(seed=42, headless=True, **given) as browser:
            step = "new_page"
            page = browser.new_page(accept_downloads=True)
            step = "goto"
            page.goto(url)
            step = "read"
            seen["text"] = page.inner_text("#t")
            seen["canvas"] = page.evaluate("() => {%s}" % CANVAS_JS)
            step = "lock"
            seen["lock"] = profile_lock(given.get("binary_path") or our_binary())
            step = "h264 encoder"
            fact(browser="ours", avc1_encoder=page.evaluate(AVC1_JS), libavcodec=host_libavcodec())
            step = "h264 playback"
            from invisible_core.seal import active_seal
            major = int(re.search(r"firefox-(\d+)", active_seal().tag).group(1))  # the engine's release, not the User-Agent's version
            fact(browser="ours", engine_major=major, h264_aac_plays=page.evaluate(PLAY_JS))
            step = "screenshot"
            seen["colours"] = colours(page.screenshot())
            step = "download folder"
            language = page.evaluate("navigator.language")
            folder = downloads_folder(os.path.dirname(given.get("binary_path") or our_binary()), language)
            fact(browser="ours", language=language, downloads_folder=folder)
            step = "download"
            with page.expect_download() as download:
                page.click("#d")
            with open(download.value.path(), "rb") as handle:
                seen["download"] = handle.read() == PAYLOAD
            step = "close"
        bad = judge(seen) + lock_findings(seen.get("lock"))
        fact(browser="ours", launch=launch, ok=not bad, step="done", error="; ".join(bad))
    except BaseException as error:
        traceback.print_exc()
        extra = {}
        if os.path.exists(log):
            extra["xvfb_stderr"] = open(log, errors="replace").read()[-1200:]
        if launch == 1 and type(error).__name__ == "TimeoutError":
            extra["browser_output"] = without_traces(browser_output)
        if launch == 1 and step == "launch":
            extra["backtrace"] = without_traces(crash_backtrace)
            extra["by_hand"] = without_traces(by_hand)
        fact(browser="ours", launch=launch, ok=False, step=step, error=("%s: %s" % (type(error).__name__, error))[:1500], **extra)


def run_reference(url, launch, mode):
    """The official Firefox through geckodriver and the WebDriver protocol (standard library only)."""
    seen, step, driver, xvfb = {}, "start", None, None
    try:
        import shutil
        import socket
        import tempfile
        work = tempfile.mkdtemp(prefix="probe-ref-")
        env = dict(os.environ)
        args = ["-headless"]
        if mode == "xvfb":
            step, args = "xvfb", []
            read, write = os.pipe()
            xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-nolisten", "tcp", "-screen", "0", "1920x1080x24"], pass_fds=[write])
            os.close(write)
            env["DISPLAY"] = ":" + os.read(read, 32).decode().strip()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        step = "geckodriver"
        driver = subprocess.Popen([os.path.join(ROOT, "ref", "geckodriver"), "--port", str(port), "--profile-root", work], env=env)
        base = "http://127.0.0.1:%d" % port

        def call(method, path, body=None):
            request = urllib.request.Request(base + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=DEADLINE) as answer:
                    return json.load(answer)["value"]
            except urllib.error.HTTPError as error:
                raise RuntimeError(json.load(error)["value"]["message"]) from None

        end = time.monotonic() + DEADLINE
        while True:
            try:
                call("GET", "/status")
                break
            except OSError:
                if driver.poll() is not None or time.monotonic() > end:
                    raise RuntimeError("geckodriver did not come up (exit %s)" % driver.poll())
                time.sleep(0.1)
        step = "launch"
        prefs = {"browser.download.folderList": 1, "browser.download.useDownloadDir": True,
                 "browser.download.always_ask_before_handling_new_types": False}
        session = "/session/" + call("POST", "/session", {"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {
            "binary": os.path.join(ROOT, "ref", "firefox", "firefox"), "args": args, "prefs": prefs}}}})["sessionId"]
        step = "goto"
        call("POST", session + "/url", {"url": url})
        step = "read"
        seen["text"] = call("POST", session + "/execute/sync", {"script": "return document.getElementById('t').innerText", "args": []})
        seen["canvas"] = call("POST", session + "/execute/sync", {"script": CANVAS_JS, "args": []})
        # the default download folder of a user, which Firefox makes at startup, named in its language: what it leaves there is retail behaviour
        language = call("POST", session + "/execute/sync", {"script": "return navigator.language", "args": []})
        downloads = os.path.join(os.path.expanduser("~"), downloads_folder(os.path.join(ROOT, "ref", "firefox"), language))
        step = "lock"
        lock = profile_lock(os.path.join(ROOT, "ref", "firefox", "firefox"))
        step = "screenshot"
        seen["colours"] = colours(base64.b64decode(call("GET", session + "/screenshot")))
        step = "download"
        call("POST", session + "/execute/sync", {"script": "document.getElementById('d').click()", "args": []})
        target, end = os.path.join(downloads, "probe.bin"), time.monotonic() + 60
        while time.monotonic() < end:
            if os.path.exists(target) and not os.path.exists(target + ".part") and os.path.getsize(target) == len(PAYLOAD):
                with open(target, "rb") as handle:
                    seen["download"] = handle.read() == PAYLOAD
                os.remove(target)  # the next launch saves the same name
                break
            time.sleep(0.1)
        step = "close"
        call("DELETE", session)
        driver.terminate()
        driver.wait()
        if xvfb:
            xvfb.terminate()
            xvfb.wait()
        shutil.rmtree(work, ignore_errors=True)
        bad = judge(seen)
        fact(browser="ref-" + mode, launch=launch, ok=not bad, step="done", error="; ".join(bad), lock=lock)
    except BaseException as error:
        traceback.print_exc()
        fact(browser="ref-" + mode, launch=launch, ok=False, step=step, error=("%s: %s" % (type(error).__name__, error))[:1500])
        for child in (driver, xvfb):
            if child and child.poll() is None:
                child.kill()


def processes():
    found = []
    for entry in os.listdir("/proc"):
        if entry.isdigit() and int(entry) not in (1, os.getpid()):
            try:
                with open("/proc/%s/stat" % entry) as handle:
                    stat = handle.read()
            except OSError:
                continue
            name, state = stat[stat.index("(") + 1:stat.rindex(")")], stat[stat.rindex(")") + 2]
            found.append(name + (" (zombie)" if state == "Z" else ""))
    return sorted(found)


def reap():
    """As the first process of a container, collect the orphans that have exited: a zombie is a process that is over and waits for this
    script, not one the browser left running. No child of the probe itself is running here."""
    try:
        while os.waitpid(-1, os.WNOHANG)[0]:
            pass
    except ChildProcessError:
        pass


def files():
    watched = {os.environ.get("HOME"), os.environ.get("TMPDIR"), "/tmp", "/dev/shm"} - {None, "", "/", "/proc"}
    found = set()
    for top in watched:
        for folder, names, leaves in os.walk(top):
            names[:] = [n for n in names if not os.path.join(folder, n).startswith(ROOT)]
            found.update(os.path.join(folder, n) for n in names + leaves if not (folder == CORES and n.startswith("xvfb-")))
    return found


def own_state(new, tmp, uid):
    """The state directory the product uses when its cache cannot be written (that exact path and no other) taken apart from the other new
    files, with what the verdict checks of it: what it is, its mode, its owner and everything in it (a directory ends with "/")."""
    path = os.path.join(tmp, "invisible-playwright-state-%d" % uid)
    if path not in new:
        return set(new), None
    info = os.lstat(path)
    entries = []
    for folder, names, leaves in os.walk(path):
        for leaf, mark in [(n, "/") for n in names] + [(n, "") for n in leaves]:
            entries.append(os.path.relpath(os.path.join(folder, leaf), path).replace(os.sep, "/") + mark)
    state = {"dir": path, "directory": stat.S_ISDIR(info.st_mode), "mode": info.st_mode & 0o7777, "owner": info.st_uid, "uid": uid,
             "entries": sorted(entries)}
    return {p for p in new if p != path and not p.startswith(path + os.sep)}, state


def shell(command):
    done = subprocess.run(command, shell=True, capture_output=True, text=True, errors="replace")
    return (done.stdout + done.stderr).strip()


def environment_facts():
    missing = {}
    cache = os.path.dirname(ENGINE) if os.path.exists(ENGINE) else os.environ["INVISIBLE_PLAYWRIGHT_CACHE_DIR"]
    for label, pattern in (("ours", cache), ("ref", os.path.join(ROOT, "ref", "firefox"))):
        lost = set()
        for folder, _, leaves in os.walk(pattern):
            for leaf in leaves:
                if leaf.endswith(".so") or leaf in ("firefox", "firefox-bin"):
                    out = shell('LD_LIBRARY_PATH="%s" ldd "%s"' % (folder, os.path.join(folder, leaf)))
                    lost.update(line.split()[0] for line in out.splitlines() if "not found" in line)
        missing[label] = sorted(lost)
    userns = subprocess.run([sys.executable, "-c", "import ctypes,sys; sys.exit(ctypes.CDLL(None).unshare(0x10000000) != 0)"]).returncode == 0
    release = dict(line.rstrip().split("=", 1) for line in open("/etc/os-release") if "=" in line)
    logs = {}
    for name in ("pip", "fetch"):
        with open(os.path.join(ROOT, name + ".rc")) as handle:
            code = int(handle.read())
        tail = open(os.path.join(ROOT, name + ".log"), errors="replace").read().strip().splitlines()[-6:]
        logs[name] = {"rc": code, "tail": "\n".join(tail) if code else ""}
    machine = shell("ldd --version | head -1; (rpm -q gtk3 pango harfbuzz fontconfig mesa-libEGL mesa-libGL libglvnd-egl 2>/dev/null || "
                    "dpkg-query -W -f='${Package} ${Version}\\n' libgtk-3-0 libgtk-3-0t64 libpango-1.0-0 libharfbuzz0b libfontconfig1 libegl1 libgl1-mesa-dri 2>/dev/null); "
                    "echo dri: $(ls /dev/dri 2>&1); echo overcommit: $(cat /proc/sys/vm/overcommit_memory); echo selinux: $(getenforce 2>&1)")
    fact(env=True, machine=machine[:900], os=release.get("PRETTY_NAME", "").strip('"'), python=sys.version.split()[0], uid=os.getuid(), pid=os.getpid(),
         home=os.environ.get("HOME"), userns=userns, missing=missing, **logs)


def child(args):
    try:
        subprocess.run([sys.executable, os.path.abspath(__file__)] + args, timeout=DEADLINE * 2)
    except subprocess.TimeoutExpired:
        fact(browser=args[0], launch=int(args[2]), ok=False, step="blocked", error="no answer within %d s" % (DEADLINE * 2))


def main():
    os.makedirs(CORES, exist_ok=True)
    home, tmp = os.environ.get("HOME"), os.environ.get("TMPDIR")
    for folder in (home, tmp):
        if folder and folder not in ("/", "/proc", "/root"):
            os.makedirs(folder, exist_ok=True)
    environment_facts()
    url = serve()
    kinds = ["ref-headless"] + (["ref-xvfb"] if shell("command -v Xvfb") else []) + ["ours"]
    for kind in kinds:
        before, running = files(), processes()
        for launch in (1, 2):
            child([kind, url, str(launch)])
        reap()
        left = processes()
        for name in running:
            if name in left:
                left.remove(name)
        new, state = own_state(files() - before, tempfile.gettempdir(), os.getuid())
        fact(browser=kind, leftovers=True, processes=left[:20], files=sorted(new)[:30], state=state)
    fact(done=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        kind, url, launch = sys.argv[1], sys.argv[2], int(sys.argv[3])
        if kind == "ours":
            run_ours(url, launch)
        else:
            run_reference(url, launch, kind[4:])
    else:
        main()

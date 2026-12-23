# Measurement, not merged: the longest profile directory with which Firefox on Windows still loads a page, retail and ours, same command line.
import http.server, itertools, json, os, platform, shutil, subprocess, sys, threading, time

ROOT = "D:\\a\\_temp\\f249"
SEEN, NUMBER = set(), itertools.count(1)


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        SEEN.add(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<p>ok</p>")

    def log_message(self, *a):
        pass


def profile_of(length):
    path = os.path.join(ROOT, "%03d" % next(NUMBER))
    while len(path) < length:
        path += "\\" + "x" * min(60, length - len(path) - 1)
        if length - len(path) == 1:
            path += "x"
    assert len(path) == length, (len(path), length)
    os.makedirs("\\\\?\\" + path)
    return path


def attempt(binary, length, port):
    profile = profile_of(length)
    token = "/%d-%d" % (length, next(NUMBER))
    started = time.time()
    child = subprocess.Popen([binary, "--wait-for-browser", "-no-remote", "-profile", profile,
                              "http://127.0.0.1:%d%s" % (port, token)])
    while token not in SEEN and child.poll() is None and time.time() - started < 60:
        time.sleep(0.2)
    loaded, code = token in SEEN, child.poll()
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)
    child.wait(30)
    time.sleep(2)
    said = {"length": length, "loaded": loaded, "exit": None if code is None else hex(code & 0xFFFFFFFF),
            "seconds": round(time.time() - started, 1)}
    print(json.dumps(said), flush=True)
    return loaded


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port, out = server.server_address[1], {}
    for name, binary in (("retail", os.environ["INVPW_RETAIL_FIREFOX"]), ("ours", os.environ["INVPW_BINARY_PATH"] if os.environ.get("INVPW_BINARY_PATH") else os.environ["FF"])):
        print("== %s build %s %s" % (name, platform.version(), binary), flush=True)
        low, high = 150, 300
        if not attempt(binary, low, port) or attempt(binary, high, port):
            out[name] = "no threshold between 150 and 300"
            continue
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if attempt(binary, middle, port) else (low, middle)
        around = {n: [attempt(binary, n, port) for _ in range(3)] for n in range(low - 2, high + 3)}
        out[name] = {"longest_that_loads": low, "around": around}
    print("RESULT " + platform.version() + " " + json.dumps(out), flush=True)


if __name__ == "__main__":
    sys.exit(main())

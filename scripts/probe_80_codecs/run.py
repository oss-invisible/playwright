"""What the declared codecs really play: serves page.html and the clips on 127.0.0.1 and lets a browser run it.

    python run.py product --clips DIR --out FILE            the published wrapper and engine
    python run.py retail  --clips DIR --out FILE --firefox EXE   a retail Firefox, no driver

The page posts one row per clip; FILE holds them all and the table is printed.
"""
import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULT = {"env": None, "rows": [], "fail": None}
DONE = threading.Event()


def handler(clips):
    manifest = json.loads((clips / "manifest.json").read_text(encoding="utf-8"))
    mime = {}
    for row in manifest:
        for name in (row["file"], row["mse"]):
            if name:
                mime[name] = row["types"][0].split(";")[0]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def reply(self, status, body, content_type, extra=()):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for key, value in extra:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self.reply(200, (HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
            name = path.rsplit("/", 1)[-1]
            file = clips / name
            if not path.startswith("/clips/") or not file.is_file():
                return self.reply(404, b"", "text/plain")
            body = file.read_bytes()
            kind = "application/json" if name.endswith(".json") else mime.get(name, "application/octet-stream")
            ranged = self.headers.get("Range", "")
            if not ranged.startswith("bytes="):
                return self.reply(200, body, kind, [("Accept-Ranges", "bytes")])
            first, _, last = ranged[6:].partition("-")
            start = int(first or 0)
            end = min(int(last) if last else len(body) - 1, len(body) - 1)
            if start > end:
                return self.reply(416, b"", kind, [("Content-Range", f"bytes */{len(body)}")])
            return self.reply(206, body[start:end + 1], kind,
                              [("Accept-Ranges", "bytes"), ("Content-Range", f"bytes {start}-{end}/{len(body)}")])

        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
            if self.path == "/env":
                RESULT["env"] = data
            elif self.path == "/row":
                RESULT["rows"].append(data)
            elif self.path == "/fail":
                RESULT["fail"] = data
                DONE.set()
            elif self.path == "/done":
                DONE.set()
            self.reply(200, b"ok", "text/plain")

    return Handler


def declared_no_hevc():
    """The two prefs of the core with HEVC declared "no", as a core that declares it would write them."""
    from invisible_core.prefs import media

    support = media._WIN_DECODE_SUPPORT.replace("video/hevc|swhw", "video/hevc|no")
    info = media._WIN_DECODING_INFO.replace("|hev1|111", "|hev1|000").replace("|hvc1|111", "|hvc1|000")
    assert support != media._WIN_DECODE_SUPPORT and info != media._WIN_DECODING_INFO
    return {"zoom.stealth.media.decode_support": chr(10).join([support, "video/av1|swhw"]),
            "zoom.stealth.media.decoding_info": info}


def product(url, seed, extra_prefs=None):
    from invisible_playwright.sync_api import InvisiblePlaywright

    with InvisiblePlaywright(seed=seed, extra_prefs=extra_prefs) as browser:
        page = browser.new_page()
        page.goto(url)
        page.click("#go")
        page.wait_for_function("window.__done === true", timeout=900_000)


def retail(url, exe):
    profile = Path(tempfile.mkdtemp(prefix="retail-codecs-"))
    prefs = {
        "media.autoplay.default": 0,
        "media.autoplay.block-webaudio": False,
        "browser.shell.checkDefaultBrowser": False,
        "browser.startup.homepage_override.mstone": "ignore",
        "browser.aboutwelcome.enabled": False,
        "datareporting.policy.dataSubmissionEnabled": False,
    }
    (profile / "user.js").write_text(
        "".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in prefs.items()), encoding="utf-8")
    browser = subprocess.Popen([exe, "-no-remote", "-wait-for-browser", "-profile", str(profile), url + "?auto=1"])
    try:
        deadline = time.time() + 900
        while not DONE.wait(5) and time.time() < deadline and browser.poll() is None:
            pass
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True)


def played(row, result):
    if result is None or result.get("why") != "ended":
        return False
    if row["kind"] == "video":
        return result.get("w") == 320 and result.get("frames", 0) >= 25 and isinstance(result.get("range"), int) and result["range"] > 20
    return result.get("t", 0) >= 0.9


def short(result):
    if result is None:
        return "-"
    text = result["why"]
    if "w" in result:
        text += f" w{result['w']} f{result['frames']} r{result['range']}"
    else:
        text += f" t{result.get('t')}"
    if result.get("err"):
        text += " [" + result["err"][:60] + "]"
    return text


def table():
    lines = [f"env: {RESULT['env']}", f"fail: {RESULT['fail']}",
             "clip | canPlayType | isTypeSupported | info file | info mse | file playback | mse playback | decodeAudioData"]
    wrong_file, wrong_mse = [], []
    for row in RESULT["rows"]:
        name = f"{row['id']}/{row['container']}"
        decoded = row.get("decoded")
        dec = "-" if decoded is None else (f"ok {decoded['s']}s peak {decoded['peak']}" if decoded["ok"] else decoded["err"])
        lines.append(" | ".join([name, row["canPlay"][0] or "no", "yes" if row["mseTypes"][0] else "no",
                                 row["infoFile"], row["infoMse"], short(row["file"]), short(row["mse"]), dec]))
        if (row["canPlay"][0] or row["infoFile"].startswith("1")) and not played(row, row["file"]):
            wrong_file.append(name)
        if row["mse"] is not None and (row["mseTypes"][0] or row["infoMse"].startswith("1")) and not played(row, row["mse"]):
            wrong_mse.append(name)
    for row in RESULT["rows"]:
        if row["id"].startswith("hevc"):
            lines.append(f"HEVC {row['id']}/{row['container']} canPlay={row['canPlay']} mse={row['mseTypes']} "
                         f"info={row['infoFile']},{row['infoMse']} file={row['file']} mseplay={row['mse']} "
                         f"webcodecs={row.get('webCodecs')}")
    lines.append(f"DECLARED AND NOT PLAYED, file: {wrong_file}")
    lines.append(f"DECLARED AND NOT PLAYED, mse: {wrong_mse}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("arm", choices=["product", "retail"])
    parser.add_argument("--clips", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--firefox")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--no-hevc", action="store_true", help="declare HEVC \"no\" through the prefs")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(args.clips.resolve()))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        if args.arm == "product":
            product(url, args.seed, declared_no_hevc() if args.no_hevc else None)
        else:
            retail(url, args.firefox)
    finally:
        args.out.write_text(json.dumps(RESULT, indent=1), encoding="utf-8")
        print(table())
        server.shutdown()
    return 0 if DONE.is_set() and not RESULT["fail"] else 1


if __name__ == "__main__":
    sys.exit(main())

"""Probe (never merged): what a page reads of 127.0.0.1, localhost and [::1] in a session with a proxy, ours beside retail Firefox.

A small forwarding proxy that plays a proxy on another machine: it serves example.com itself, records every request for a loopback
target and answers it 502, and forwards everything else. Two real servers listen on this machine (127.0.0.1 and ::1)."""
import json, os, select, socket, subprocess, tempfile, threading, time
from probe_common import download_159, kill

LOOP = ("127.0.0.1", "localhost", "::1")
SEEN, REPORTS = [], {}

PAGE = """<!doctype html><script>
const q = new URLSearchParams(location.search), open4 = q.get('open'), closed = q.get('closed');
function timed(start) { return new Promise(done => { const t = performance.now();
  const end = what => done(what + ' ' + Math.round(performance.now() - t) + 'ms');
  setTimeout(() => end('pending'), 8000); start(end); }); }
(async () => {
  const out = {};
  for (const host of ['127.0.0.1', 'localhost', '[::1]']) for (const [state, port] of [['open', open4], ['closed', closed]]) {
    out['fetch ' + host + ' ' + state] = await timed(end => fetch('http://' + host + ':' + port + '/x', {mode: 'no-cors', cache: 'no-store'})
      .then(r => end('resolved ' + r.type), e => end('rejected ' + e.name)));
    out['ws ' + host + ' ' + state] = await timed(end => { const s = new WebSocket('ws://' + host + ':' + port + '/w');
      s.onopen = () => end('open'); s.onclose = e => end('close ' + e.code); });
  }
  try { out['permission loopback-network'] = (await navigator.permissions.query({name: 'loopback-network'})).state; }
  catch (e) { out['permission loopback-network'] = e.name; }
  await fetch('/report?label=' + q.get('label'), {method: 'POST', body: JSON.stringify(out)});
})();
</script>"""


def answer(c, status, body=b"", kind="text/plain"):
    c.sendall(f"HTTP/1.1 {status}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\nAccess-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n".encode() + body)


def head_of(c):
    data = b""
    while b"\r\n\r\n" not in data:
        more = c.recv(65536)
        if not more:
            return None, b""
        data += more
    head, _, rest = data.partition(b"\r\n\r\n")
    return head.decode("latin-1"), rest


def pipe(a, b):
    while True:
        ready, _, _ = select.select([a, b], [], [], 60)
        if not ready:
            return
        for s in ready:
            data = s.recv(65536)
            if not data:
                return
            (b if s is a else a).sendall(data)


def split(authority, default):
    if authority.startswith("["):
        host, _, port = authority[1:].partition("]")
        return host, int(port[1:] or default)
    host, _, port = authority.partition(":")
    return host, int(port or default)


def page(c, path, head, rest):
    if path.startswith("/report"):
        length = int([l.split(":", 1)[1] for l in head.split("\r\n") if l.lower().startswith("content-length")][0])
        while len(rest) < length:
            rest += c.recv(65536)
        REPORTS[path.split("label=")[1]] = json.loads(rest)
        return answer(c, "200 OK")
    answer(c, "200 OK", PAGE.encode() if path.startswith("/?") else b"", "text/html")


def serve(c):
    try:
        head, rest = head_of(c)
        if head is None:
            return
        method, target, _ = head.split("\r\n")[0].split(" ")
        print(f"proxy got {time.time():.1f} {method} {target[:100]}", flush=True)
        if method == "CONNECT":
            host, port = split(target, 443)
            if host in LOOP:
                SEEN.append(f"CONNECT {target}")
                return answer(c, "502 Bad Gateway")
            if host == "example.com" or port == c.getsockname()[1]:  # ours gives the proxy the address it resolved by DoH
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                head, rest = head_of(c)
                print(f"proxy got in the tunnel to {target}: {(head or 'nothing')[:100]!r}", flush=True)
                if head is None:
                    return
                return page(c, head.split(" ")[1], head, rest)
            up = socket.create_connection((host, port), timeout=20)
            c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            return pipe(c, up)
        if target.startswith("/"):
            return page(c, target, head, rest)
        authority, _, path = target[len("http://"):].partition("/")
        host, port = split(authority, 80)
        if host in LOOP:
            SEEN.append(f"{method} {target}")
            return answer(c, "502 Bad Gateway")
        if host == "example.com":
            return page(c, "/" + path, head, rest)
        up = socket.create_connection((host, port), timeout=20)
        up.sendall(head.replace(target, "/" + path, 1).encode("latin-1") + b"\r\n\r\n" + rest)
        pipe(c, up)
    except (OSError, ValueError, IndexError):
        pass
    finally:
        c.close()


def local(c):
    try:
        head, _ = head_of(c)
        if head is not None:
            answer(c, "200 OK", b"here")
    except OSError:
        pass
    finally:
        c.close()


def listen(address, port, handler):
    s = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET)
    s.bind((address, port))
    s.listen(128)

    def loop():
        while True:
            c, _ = s.accept()
            threading.Thread(target=handler, args=(c,), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return s.getsockname()[1]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def show(label):
    deadline = time.time() + 120
    while label not in REPORTS and time.time() < deadline:
        time.sleep(1)
    for key, value in REPORTS.get(label, {"no report": ""}).items():
        print(f"{label}: {key} = {value}", flush=True)
    print(f"{label}: the proxy saw {len(SEEN)} loopback requests {sorted(set(SEEN))}", flush=True)
    SEEN.clear()


def retail(exe, label, url, proxy_port):
    profile = tempfile.mkdtemp()
    if proxy_port:
        prefs = {"type": 1, "http": '"127.0.0.1"', "http_port": proxy_port, "ssl": '"127.0.0.1"', "ssl_port": proxy_port}
        with open(os.path.join(profile, "user.js"), "w") as f:
            f.writelines(f'user_pref("network.proxy.{k}", {v});\n' for k, v in prefs.items())
    p = subprocess.Popen([exe, "--headless", "--no-remote", "--profile", profile, url + "&label=" + label],
                         start_new_session=os.name != "nt")
    show(label)
    kill(p)


def main():
    from invisible_playwright import InvisiblePlaywright

    proxy = listen("127.0.0.1", 0, serve)
    opened = listen("127.0.0.1", 0, local)
    listen("::1", opened, local)
    url = f"http://example.com:{proxy}/?open={opened}&closed={free_port()}"
    exe = download_159()
    retail(exe, "retail159-proxy", url, proxy)
    retail(exe, "retail159-direct", url, None)
    with InvisiblePlaywright(proxy={"server": f"http://127.0.0.1:{proxy}"}) as browser:
        try:
            browser.new_page().goto(url + "&label=ours-proxy", timeout=60000)
        except Exception as e:
            print(f"ours-proxy: goto failed: {e}", flush=True)
        show("ours-proxy")


main()

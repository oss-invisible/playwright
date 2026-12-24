"""Study only: what a Cache write over the quota says on the retail Firefox. The quota is that of the test: a fixed limit of 128 MiB of temporary storage,
a fifth of it for one site; blocks of 4 MiB of random bytes until one is refused. No verdict."""
import json
import time

import _retail_reference
from wheel_zoom_retail_measure import serve
import wheel_zoom_retail_measure as page_server
from wheel_retail_measure import script  # also puts tests/ on the path
from _retail_reference import RetailDriver, RetailSession, retail_executable

WRITE = """
window.__out = null;
(async () => {
  const quota = (await navigator.storage.estimate()).quota;
  const cache = await caches.open('quota');
  let written = 0, refused = null;
  for (; written < 14 && !refused; written++) {
    const bytes = new Uint8Array(4 * 1024 * 1024);
    for (let at = 0; at < bytes.length; at += 65536) crypto.getRandomValues(bytes.subarray(at, at + 65536));
    try { await cache.put('/block-' + written, new Response(bytes)); }
    catch (e) { refused = {name: e.name, message: e.message, code: e.code, result: e.result, type: Object.prototype.toString.call(e), domException: e instanceof DOMException}; break; }
  }
  window.__out = {quota, written, refused, usage: (await navigator.storage.estimate()).usage, ua: navigator.userAgent};
})().catch(e => window.__out = {error: String(e)});
"""


def main():
    _retail_reference.PROFILE_PREFS["dom.quotaManager.temporaryStorage.fixedLimit"] = 131072
    page_server.PAGES["/quota"] = "<!doctype html><title>quota</title>"
    port = serve("127.0.0.1", 0)
    with RetailSession(retail_executable(), 1.0) as session:
        RetailDriver(session).goto("http://127.0.0.1:%d/quota" % port)
        script(session, "const s = document.createElement('script'); s.textContent = %s; document.body.append(s);" % json.dumps(WRITE))
        for _ in range(300):
            time.sleep(0.2)
            out = script(session, "return JSON.stringify(window.__out);")
            if out != "null":
                break
        print("write over the quota:", out)


if __name__ == "__main__":
    main()

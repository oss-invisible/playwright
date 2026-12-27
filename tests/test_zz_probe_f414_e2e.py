"""Study, never merged (F414): the order in which a page gets the message of a cross-site iframe and the load of that iframe, on ours and on retail.

The iframe posts a message from its own load handler, so the two events of the parent page are a race, and the WPT page redirect-keepalive loses its message when
the message comes first (keepalive-helper.js listens for it only after the load). Three iframes: one that only posts, one that starts a fetch first, one that
starts a keepalive fetch first (what the WPT page does). It asserts nothing about the orders: it records them.
"""
import json
import os
from pathlib import Path

import pytest

from _fission_frames import Sites
from _retail_reference import RetailDriver, RetailSession, retail_executable
from _window_origin import CASES, launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = sorted(CASES)[0]
OUT = Path(os.environ.get("PROBE_OUT", "probe-out"))
SHARD = int(os.environ.get("PROBE_SHARD", "1"))
BLOCKS = 10
PER_BLOCK = 20
VARIANTS = ["msg", "fetch", "keepalive"]
DEADLINE_S = 600.0

FRAME = """<!doctype html><meta charset="utf-8"><script>
const q = new URL(location.href).searchParams, v = q.get('v'), i = q.get('i');
addEventListener('load', () => {
  if (v === 'fetch') fetch('/sink?i=' + v + i);
  if (v === 'keepalive') fetch('/sink?i=' + v + i, {keepalive: true});
  parent.postMessage(v + i, '*');
});
</script>"""

TOP = """<!doctype html><meta charset="utf-8"><body><script>
const FRAME = %s, VARIANTS = %s, BLOCKS = %d, PER_BLOCK = %d;
function one(v, i) {
  return new Promise(resolve => {
    const order = [], frame = document.createElement('iframe');
    const seen = what => { order.push(what); if (order.length === 2) { removeEventListener('message', onMessage); frame.remove(); resolve(order[0]); } };
    const onMessage = event => { if (event.data === v + i) seen('message'); };
    addEventListener('message', onMessage);
    frame.addEventListener('load', () => seen('load'), {once: true});
    frame.src = FRAME + '?v=' + v + '&i=' + i;
    document.body.appendChild(frame);
  });
}
(async () => {
  const counts = {};
  for (const v of VARIANTS) counts[v] = {messageFirst: 0, loadFirst: 0};
  let i = 0;
  for (let block = 0; block < BLOCKS; block++) {
    for (let k = 0; k < VARIANTS.length; k++) {
      const v = VARIANTS[(block + k) %% VARIANTS.length];
      for (let n = 0; n < PER_BLOCK; n++) counts[v][(await one(v, ++i)) + 'First']++;
    }
    document.documentElement.setAttribute('data-step', String(block + 1));
  }
  document.documentElement.setAttribute('data-result', JSON.stringify(counts));
})();
</script>"""

RESULT_JS = "document.documentElement.getAttribute('data-result')"
STEP_JS = "document.documentElement.getAttribute('data-step')"


def _retail(executable, url):
    with RetailSession(executable, CASES[CASE][0]) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        wait_for(driver, lambda: driver.eval(RESULT_JS) is not None, DEADLINE_S)
        said, step = driver.eval(RESULT_JS), driver.eval(STEP_JS)
    return json.loads(said) if said is not None else {"failed": "no end before the guard", "step": step}


def _ours(firefox_binary, url):
    with launch_case(firefox_binary, CASE) as browser:
        page = browser.new_page()
        page.goto(url)
        wait_for(page, lambda: page.get_attribute("html", "data-result") is not None, DEADLINE_S)
        said, step = page.get_attribute("html", "data-result"), page.get_attribute("html", "data-step")
    return json.loads(said) if said is not None else {"failed": "no end before the guard", "step": step}


def test_probe_the_order_of_the_message_and_the_load(firefox_binary):
    executable = retail_executable()
    with Sites() as sites:
        sites.route("B", "/frame", FRAME)
        sites.route("B", "/sink", "ok", ctype="text/plain")
        sites.route("A", "/top", TOP % (json.dumps(sites.url("B", "/frame")), json.dumps(VARIANTS), BLOCKS, PER_BLOCK))
        url = sites.url("A", "/top")
        arms = [("retail", lambda: _retail(executable, url)), ("ours", lambda: _ours(firefox_binary, url))]
        if SHARD % 2 == 0:
            arms.reverse()
        record = {}
        for name, run in arms:
            record[name] = run()
            print("%s: %s" % (name, json.dumps(record[name])), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "order.json").write_text(json.dumps(record), encoding="utf-8")

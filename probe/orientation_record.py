"""Probe (not merged): what screen.orientation.lock() does in a fullscreen page, on retail Windows and on ours. Prints ``RECORD {json}``.

Run as ``python probe/orientation_record.py retail|ours``.
"""
import json
import os
import sys

from _fission_frames import Sites
from _waits import wait_until

PAGE = """<!doctype html><meta charset=utf-8><title>orientation</title><body style='margin:0'>
<button id=b style='position:fixed;left:0;top:0;width:300px;height:100px'>go</button><pre id=out></pre><script>
const log = [];
const say = x => log.push(x);
function lock(tag, kind) {
  const settled = () => {};
  return screen.orientation.lock(kind).then(() => say(tag + ' resolved'), e => say(tag + ' ' + e.name + ': ' + e.message)).then(settled);
}
async function outside() {
  const p = lock('outside', 'portrait'); queueMicrotask(() => say('microtask after outside')); setTimeout(() => say('timeout after outside'), 0);
  await p;
}
async function inside() {
  const a = lock('first', 'portrait'), b = lock('second', 'landscape');
  queueMicrotask(() => say('microtask after two')); setTimeout(() => say('timeout after two'), 0);
  await Promise.all([a, b]);
  for (const kind of ['landscape', 'any', 'natural', 'portrait-secondary']) {
    const p = lock(kind, kind); setTimeout(() => say('timeout after ' + kind), 0); await p; await new Promise(r => setTimeout(r, 50));
  }
  try { screen.orientation.unlock(); say('unlock ok'); } catch (e) { say('unlock ' + e.name); }
  say('type ' + screen.orientation.type + ' ' + screen.orientation.angle);
  window.done = true;
}
document.getElementById('b').onclick = async () => {
  await outside();
  try { await document.documentElement.requestFullscreen(); say('fullscreen'); } catch (e) { say('no fullscreen ' + e.name); }
  await inside();
};
window.result = () => window.done ? JSON.stringify(log) : '';
window.all = () => JSON.stringify(log);
</script>"""


def _read(driver, url):
    driver.goto(url)
    driver.click(100, 40)
    wait_until(lambda: driver.eval("window.result()"), 30, lambda: driver.wait_for_timeout(100))
    return json.loads(driver.eval("window.all()"))


def main(side):
    with Sites() as sites:
        sites.route("A", "/o", PAGE)
        url = sites.url("A", "/o")
        if side == "retail":
            from _retail_reference import RetailDriver, RetailSession, retail_executable

            os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
            with RetailSession(retail_executable(), 1.0) as session:
                return _read(RetailDriver(session), url)
        from _retail_reference import PlaywrightDriver
        from _window_origin import launch_case

        with launch_case(os.environ["FF"], "1920x1080-dpr1.0") as browser:
            return _read(PlaywrightDriver(browser.new_page(), None), url)


if __name__ == "__main__":
    print("RECORD " + sys.argv[1] + " " + json.dumps(main(sys.argv[1])))
